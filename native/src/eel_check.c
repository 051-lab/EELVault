/*
 * eel_check.c — host-faithful native RJDSP EEL2 validator.
 *
 * This validator uses the vendored NSEEL compiler from JamesDSPManager
 * 1b9f89dbd4b332a07724beb41d58bc2ffcb05395 and follows the current
 * LiveProg order for @init, @slider, @block, and @sample. It emits
 * JSON diagnostics or renders interleaved stereo PCM for signal tests.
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

enum LiveProgSection { INIT, SLIDER, BLOCK, SAMPLE, SECTION_COUNT };
static const char *const section_names[] = { "@init", "@slider", "@block", "@sample" };
static const int compile_errors[] = { -1, -4, -5, -3 };
enum { RENDER_BLOCK_FRAMES = 64 };

typedef struct {
    NSEEL_CODEHANDLE code[SECTION_COUNT];
    NSEEL_VMCTX vm;
    float *samplesblock;
    float *input1;
    float *input2;
} LiveProg;

static void free_program(LiveProg *pg)
{
    for (int i = 0; i < SECTION_COUNT; ++i)
        if (pg->code[i]) NSEEL_code_free(pg->code[i]);
    if (pg->vm) NSEEL_VM_free(pg->vm);
}

static const char* checkErrorCode(int errCode)
{
    switch (errCode) {
    case 0:  return "@init section not found";
    case -1: return "Syntax error at @init section";
    case -2: return "@sample section not found";
    case -3: return "Syntax error at @sample section";
    case -4: return "Syntax error at @slider section";
    case -5: return "Syntax error at @block section";
    case -7: return "Could not allocate the validator program";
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

static int load_program(LiveProg *pg, const char *source, float sample_rate)
{
    const char *markers[SECTION_COUNT];
    for (int i = 0; i < SECTION_COUNT; ++i)
        markers[i] = find_marker(source, section_names[i]);
    if (!markers[INIT]) return 0;
    if (!markers[SAMPLE]) return -2;

    pg->vm = NSEEL_VM_alloc();
    if (!pg->vm) return -7;
    NSEEL_init_memRegion(pg->vm);
    float *rate = NSEEL_VM_regvar(pg->vm, "srate");
    pg->samplesblock = NSEEL_VM_regvar(pg->vm, "samplesblock");
    pg->input1 = NSEEL_VM_regvar(pg->vm, "spl0");
    pg->input2 = NSEEL_VM_regvar(pg->vm, "spl1");
    if (!rate || !pg->samplesblock || !pg->input1 || !pg->input2) return -7;
    *rate = sample_rate;
    *pg->samplesblock = RENDER_BLOCK_FRAMES;

    for (int i = 0; i < SECTION_COUNT; ++i) {
        if (!markers[i]) continue;
        const char *start = markers[i] + strlen(section_names[i]);
        const char *end = source + strlen(source);
        for (int j = 0; j < SECTION_COUNT; ++j)
            if (markers[j] && markers[j] > start && markers[j] < end) end = markers[j];
        size_t length = (size_t)(end - start);
        char *body = (char *)malloc(length + 1);
        if (!body) return -7;
        memcpy(body, start, length);
        body[length] = '\0';
        pg->code[i] = i == INIT
            ? NSEEL_code_compile_ex(pg->vm, body, 0, 1)
            : NSEEL_code_compile(pg->vm, body, 0);
        free(body);
        if (!pg->code[i]) return compile_errors[i];
    }
    NSEEL_code_execute(pg->code[INIT]);
    if (pg->code[SLIDER]) NSEEL_code_execute(pg->code[SLIDER]);
    return 1;
}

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
    int ret = load_program(&pg, buf, sr);
    if (ret <= 0) {
        fprintf(stderr, "eel_check: compile failed rc=%d %s\n", ret, checkErrorCode(ret));
        free_program(&pg);
        free(buf);
        free(inbuf);
        return 1;
    }

    FILE *fout = fopen(outPath, "wb");
    if (!fout) {
        fprintf(stderr, "eel_check: cannot write %s\n", outPath);
        free_program(&pg);
        free(buf);
        free(inbuf);
        return 2;
    }
    /* LiveProgProcess: per-sample, set spl0/spl1, execute, sanitize NaN/Inf */
    for (long i = 0; i < nframes; i++) {
        if (i % RENDER_BLOCK_FRAMES == 0) {
            const long remaining = nframes - i;
            *pg.samplesblock = (float)(remaining < RENDER_BLOCK_FRAMES ? remaining : RENDER_BLOCK_FRAMES);
            if (pg.code[BLOCK]) NSEEL_code_execute(pg.code[BLOCK]);
        }
        *pg.input1 = inbuf[i*2 + 0];
        *pg.input2 = inbuf[i*2 + 1];
        NSEEL_code_execute(pg.code[SAMPLE]);
        float o0 = *pg.input1, o1 = *pg.input2;
        if (eel_bad(o0)) o0 = 0.0f;
        if (eel_bad(o1)) o1 = 0.0f;
        fwrite(&o0, sizeof(float), 1, fout);
        fwrite(&o1, sizeof(float), 1, fout);
    }
    fclose(fout);

    free_program(&pg);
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

    LiveProg pg;
    memset(&pg, 0, sizeof(pg));
    int ret = load_program(&pg, buf, 48000.0f);
    char *nseelErr = pg.vm ? NSEEL_code_getcodeerror(pg.vm) : NULL;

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
    for (int i = 0; i < SECTION_COUNT; ++i) {
        const char *marker = find_marker(buf, section_names[i]);
        printf("    \"%s\": { \"found\": %s, \"char_start\": %ld }%s\n",
               section_names[i] + 1, marker ? "true" : "false",
               marker ? (long)(marker - buf) : -1L, i + 1 < SECTION_COUNT ? "," : "");
    }
    printf("  }\n");
    printf("}\n");

    free_program(&pg);
    free(buf);
    return (ret > 0) ? 0 : 1;
}
