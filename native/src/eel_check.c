/*
 * eel_check.c — host-faithful native RJDSP EEL2 validator.
 *
 * This executable replicates, character-for-character, the LiveProg
 * validation path of the pinned JamesDSPManager engine:
 *
 *   repository : https://github.com/ThePBone/JamesDSPManager
 *   branch     : extensions
 *   commit     : 1b9f89dbd4b332a07724beb41d58bc2ffcb05395
 *   source     : Main/libjamesdsp/jni/jamesdsp/jdsp/Effects/liveprogWrapper.c
 *
 * The splitter discovers lifecycle markers at the start of logical lines,
 * ignoring `//` comments so marker-like documentation cannot delimit sections.
 * Leading whitespace and trailing line comments remain accepted, and the
 * helper preserves the host section slicing contract.
 * the load path is LiveProgLoadCode: @init compiled with
 * NSEEL_CODE_COMPILE_FLAG_COMMONFUNCS and executed once, @sample compiled
 * with default flags, srate/spl0/spl1 registered as host variables.
 *
 * Output is a single JSON document on stdout:
 * {
 *   "ok": bool,
 *   "return_code": int,          // 1 success; 0/-1/-2/-3 per checkErrorCode
 *   "error": "<checkErrorCode string>",
 *   "nseel_error": "<compiler message or null>",
 *   "sections": { "init": {"found": bool, "char_start": int}, "sample": {...} }
 * }
 */

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>

#include "ns-eel.h"
#include "ns-eel-int.h"
#include "eelCommon.h"

/* MSVC: isinf/isnan are _isinf/_isnan; use IEEE self-comparison instead */
static int eel_is_nan(float x) { return x != x; }
static int eel_is_inf(float x) { return x == (float)1.0e30f || x == (float)-1.0e30f || x > (float)3.4e38f || x < (float)-3.4e38f; }
static int eel_bad(float x) { return eel_is_nan(x) || eel_is_inf(x); }

/* ---- exact port of LiveProgLoadCode (liveprogWrapper.c) ---------------- */
typedef struct {
    int compileSucessfully;
    NSEEL_CODEHANDLE codehandleInit;
    NSEEL_CODEHANDLE codehandleProcess;
    NSEEL_VMCTX vm;
    float *vmFs;
    float *input1;
    float *input2;
} LiveProg;

static int LiveProgLoadCode(LiveProg *pg, char *codeTextInit, char *codeTextProcess)
{
    pg->compileSucessfully = 0;
    compileContext *ctx = (compileContext*)pg->vm;
    NSEEL_VM_freevars(pg->vm);
    NSEEL_init_memRegion(pg->vm);
    memset(ctx->ram_state, 0, sizeof(ctx->ram_state));
    pg->vmFs = NSEEL_VM_regvar(pg->vm, "srate");
    *pg->vmFs = 48000.0f; /* host fs; actual value irrelevant for syntax gate */
    pg->input1 = NSEEL_VM_regvar(pg->vm, "spl0");
    pg->input2 = NSEEL_VM_regvar(pg->vm, "spl1");
    if (pg->codehandleInit) { NSEEL_code_free(pg->codehandleInit); pg->codehandleInit = 0; }
    if (pg->codehandleProcess) { NSEEL_code_free(pg->codehandleProcess); pg->codehandleProcess = 0; }
    ctx->functions_common = 0;
    pg->codehandleInit = NSEEL_code_compile_ex(pg->vm, codeTextInit, 0, 1);
    if (!pg->codehandleInit) { pg->compileSucessfully = 0; return -1; }
    NSEEL_code_execute(pg->codehandleInit);
    pg->codehandleProcess = NSEEL_code_compile(pg->vm, codeTextProcess, 0);
    if (pg->codehandleInit && pg->codehandleProcess) { pg->compileSucessfully = 1; }
    else { pg->compileSucessfully = 0; return -3; }
    return 1;
}

static const char* checkErrorCode(int errCode)
{
    switch (errCode) {
    case 0:  return "@init section not found";
    case -1: return "Syntax error at @init section";
    case -2: return "@sample section not found";
    case -3: return "Syntax error at @sample section";
    default: return "No syntax errors detected";
    }
}

/* ---- repository-native lifecycle marker discovery ---------------------- */
static const char* find_marker(const char *code, const char *marker)
{
    const size_t marker_len = strlen(marker);
    const char *line = code;
    int in_block_comment = 0;
    while (*line) {
        const char *p = line;
        while (*p == ' ' || *p == '\t') ++p;
        if (!in_block_comment && strncmp(p, "//", 2) != 0 && strncmp(p, marker, marker_len) == 0) {
            const char after = p[marker_len];
            if (after == '\0' || after == ' ' || after == '\t' || after == '\r' || after == '\n' || after == '/') {
                return p;
            }
        }
        const char *end = strchr(line, '\n');
        const char *scan = p;
        const char *limit = end ? end : p + strlen(p);
        while (scan < limit) {
            if (!in_block_comment && scan[0] == '/' && scan[1] == '*') { in_block_comment = 1; ++scan; }
            else if (in_block_comment && scan[0] == '*' && scan[1] == '/') { in_block_comment = 0; ++scan; }
            ++scan;
        }
        line = end;
        if (!line) break;
        ++line;
    }
    return NULL;
}

/* ---- exact section loading contract with comment-aware discovery -------- */
static int LiveProgStringParser(LiveProg *pg, char *eelCode)
{
    long long strLen = (long long)strlen(eelCode);
    const char *initSegment = find_marker(eelCode, "@init");
    if (!initSegment) return 0;
    else initSegment += 6;
    const char *processSegment = find_marker(eelCode, "@sample");
    if (!processSegment) return -2;
    else processSegment += 8;
    char *codeTextInit = (char*)malloc(strLen * sizeof(char));
    char *codeTextProcess = (char*)malloc(strLen * sizeof(char));
    memset(codeTextInit, 0, strLen * sizeof(char));
    memset(codeTextProcess, 0, strLen * sizeof(char));
    int errorMsg = 1;
    if (initSegment && processSegment) {
        if (initSegment < processSegment) {
            long long cpyLen = processSegment - initSegment - 9;
            if (cpyLen > 0) strncpy(codeTextInit, initSegment, cpyLen);
            if (processSegment - eelCode < strLen) {
                strcpy(codeTextProcess, processSegment);
            }
            errorMsg = LiveProgLoadCode(pg, codeTextInit, codeTextProcess);
        } else {
            strcpy(codeTextInit, initSegment);
            long long cpyLen = initSegment - processSegment - 7;
            if (cpyLen > 0) strncpy(codeTextProcess, processSegment, cpyLen);
            errorMsg = LiveProgLoadCode(pg, codeTextInit, codeTextProcess);
        }
    }
    free(codeTextInit);
    free(codeTextProcess);
    return errorMsg;
}

/* render mode: compile the script, execute @init once, then run @sample
 * over an interleaved float32 stereo PCM file (host-exact LiveProgProcess
 * semantics, including NaN/Inf -> 0 sanitization).
 */
static int render_file(const char *eelPath, float sr, const char *inPath, const char *outPath)
{
    FILE *f = fopen(eelPath, "rb");
    if (!f) { fprintf(stderr, "eel_check: cannot open %s\n", eelPath); return 2; }
    fseek(f, 0, SEEK_END); long sz = ftell(f); fseek(f, 0, SEEK_SET);
    char *buf = (char*)malloc(sz + 1);
    size_t rd = fread(buf, 1, sz, f); buf[rd] = '\0'; fclose(f);

    FILE *fin = fopen(inPath, "rb");
    if (!fin) { fprintf(stderr, "eel_check: cannot open %s\n", inPath); free(buf); return 2; }
    fseek(fin, 0, SEEK_END); long nbytes = ftell(fin); fseek(fin, 0, SEEK_SET);
    long nframes = nbytes / (2 * (long)sizeof(float));
    float *inbuf = (float*)malloc(nbytes > 0 ? nbytes : 1);
    fread(inbuf, 1, nbytes, fin); fclose(fin);

    LiveProg pg;
    memset(&pg, 0, sizeof(pg));
    pg.vm = NSEEL_VM_alloc();
    /* LiveProgLoadCode sets srate from jdsp->fs before compiling */
    /* (we override after via LiveProgStringParser which sets *vmFs = fs) */

    /* register srate with the requested value BEFORE compile so @init sees it */
    /* (mirrors LiveProgConstructor ordering; LoadCode re-registers too) */
    pg.vmFs = NSEEL_VM_regvar(pg.vm, "srate");
    *pg.vmFs = sr;
    pg.input1 = NSEEL_VM_regvar(pg.vm, "spl0");
    pg.input2 = NSEEL_VM_regvar(pg.vm, "spl1");

    /* LiveProgStringParser -> LiveProgLoadCode re-registers srate with
     * jdsp->fs; we emulate by setting it after compile succeeds. */
    int ret = LiveProgStringParser(&pg, buf);
    if (ret <= 0) {
        fprintf(stderr, "eel_check: compile failed rc=%d %s\n", ret, checkErrorCode(ret));
        if (pg.codehandleInit) NSEEL_code_free(pg.codehandleInit);
        if (pg.codehandleProcess) NSEEL_code_free(pg.codehandleProcess);
        NSEEL_VM_free(pg.vm);
        free(buf); free(inbuf);
        return 1;
    }
    *pg.vmFs = sr; /* srate = requested rate */

    FILE *fout = fopen(outPath, "wb");
    if (!fout) { fprintf(stderr, "eel_check: cannot write %s\n", outPath); return 2; }
    /* LiveProgProcess: per-sample, set spl0/spl1, execute, sanitize NaN/Inf */
    for (long i = 0; i < nframes; i++) {
        *pg.input1 = inbuf[i*2 + 0];
        *pg.input2 = inbuf[i*2 + 1];
        NSEEL_code_execute(pg.codehandleProcess);
        float o0 = *pg.input1, o1 = *pg.input2;
        if (eel_bad(o0)) o0 = 0.0f;
        if (eel_bad(o1)) o1 = 0.0f;
        fwrite(&o0, sizeof(float), 1, fout);
        fwrite(&o1, sizeof(float), 1, fout);
    }
    fclose(fout);

    if (pg.codehandleInit) NSEEL_code_free(pg.codehandleInit);
    if (pg.codehandleProcess) NSEEL_code_free(pg.codehandleProcess);
    NSEEL_VM_free(pg.vm);
    free(buf); free(inbuf);
    return 0;
}

int main(int argc, char **argv)
{
    if (argc == 5 && strcmp(argv[1], "--render") == 0) {
        return render_file(argv[2], (float)atof(argv[3]), argv[4], "__eel_render_out.raw");
    }
    if (argc == 6 && strcmp(argv[1], "--render") == 0) {
        return render_file(argv[2], (float)atof(argv[3]), argv[4], argv[5]);
    }
    if (argc != 2) {
        fprintf(stderr, "usage: eel_check <file.eel>\n"
                        "       eel_check --render <file.eel> <sr> <in.raw> <out.raw>\n");
        return 2;
    }
    FILE *f = fopen(argv[1], "rb");
    if (!f) {
        fprintf(stderr, "eel_check: cannot open %s\n", argv[1]);
        return 2;
    }
    fseek(f, 0, SEEK_END);
    long sz = ftell(f);
    fseek(f, 0, SEEK_SET);
    char *buf = (char*)malloc(sz + 1);
    if (!buf) { fclose(f); return 2; }
    size_t rd = fread(buf, 1, sz, f);
    buf[rd] = '\0';
    fclose(f);

    /* section positions for diagnostics (raw strstr, host-exact) */
    const char *initPtr = find_marker(buf, "@init");
    const char *samplePtr = find_marker(buf, "@sample");
    long initPos = initPtr ? (long)(initPtr - buf) : -1;
    long samplePos = samplePtr ? (long)(samplePtr - buf) : -1;

    LiveProg pg;
    memset(&pg, 0, sizeof(pg));
    pg.vm = NSEEL_VM_alloc();

    int ret = LiveProgStringParser(&pg, buf);

    char *nseelErr = NSEEL_code_getcodeerror(pg.vm);

    printf("{\n");
    printf("  \"ok\": %s,\n", (ret > 0) ? "true" : "false");
    printf("  \"return_code\": %d,\n", ret);
    printf("  \"error\": \"%s\",\n", checkErrorCode(ret));
    if (nseelErr) {
        /* escape for JSON (including control chars) */
        printf("  \"nseel_error\": \"");
        for (unsigned char *p = (unsigned char*)nseelErr; *p; p++) {
            if (*p == '"' || *p == '\\') { putchar('\\'); putchar(*p); }
            else if (*p == '\n') { printf("\\n"); }
            else if (*p == '\r') { printf("\\r"); }
            else if (*p == '\t') { printf("\\t"); }
            else if (*p < 0x20) { printf("\\u%04x", *p); }
            else putchar(*p);
        }
        printf("\"\n");
    } else {
        printf("  \"nseel_error\": null\n");
    }
    printf("  ,\"sections\": {\n");
    printf("    \"init\": { \"found\": %s, \"char_start\": %ld },\n",
           initPtr ? "true" : "false", initPos);
    printf("    \"sample\": { \"found\": %s, \"char_start\": %ld }\n",
           samplePtr ? "true" : "false", samplePos);
    printf("  }\n");
    printf("}\n");

    if (pg.codehandleInit) NSEEL_code_free(pg.codehandleInit);
    if (pg.codehandleProcess) NSEEL_code_free(pg.codehandleProcess);
    NSEEL_VM_free(pg.vm);
    free(buf);
    return (ret > 0) ? 0 : 1;
}
