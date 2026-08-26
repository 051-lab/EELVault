/*
 * audiogate.c — AAudio playback+capture bridge for rooted Android
 *
 * Plays raw 32-bit float PCM through AAudio (hitting the full Android audio
 * pipeline including RJDSP effects), simultaneously captures from a
 * configurable input device, and writes the captured PCM to a file.
 *
 * Build:
 *   $ANDROID_NDK_HOME/toolchains/llvm/prebuilt/<host>/bin/aarch64-linux-android34-clang \
 *     -static -o audiogate audiogate.c -laaudio -lm
 *
 * Usage (on device):
 *   audiogate <in.pcm> <out.pcm> [--sr 48000] [--ch 2] [--dur 5.0] \
 *             [--preset 5] [--capture-device 0]
 *
 * The binary takes raw 32-bit float interleaved PCM as input and writes the
 * same format as output. The Python workbench wraps/unwraps WAV headers.
 *
 * Capture strategy: on a rooted device, try AAudio input presets until one
 * returns the processed output. The most likely candidates:
 *   --preset 5  = VOICE_RECOGNITION (often routed to output mix on rooted)
 *   --preset 0  = GENERIC (the default)
 *   --preset 8  = UNPROCESSED (might bypass effects — not what we want)
 *
 * If REMOTE_SUBMIX is available, route through device ID instead of preset.
 */

#include <aaudio/AAudio.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define DEFAULT_SR      48000
#define DEFAULT_CH      2
#define DEFAULT_DUR     5.0
#define FRAMES_PER_BURST 256

typedef struct {
    const char *in_path;
    const char *out_path;
    int32_t     sr;
    int32_t     channels;
    double      max_dur_s;
    int32_t     capture_preset;
    int32_t     capture_device;   /* -1 = use preset, >=0 = use explicit device */
    int32_t     session_id;       /* -1 = don't set, >=0 = attach to this AudioSession */
} Config;

/* ------------------------------------------------------------------ parse -- */

static void die(const char *msg) {
    fprintf(stderr, "audiogate: %s\n", msg);
    exit(1);
}

static int parse_int(const char *s) {
    char *end;
    long v = strtol(s, &end, 10);
    if (*end != '\0') die("invalid integer argument");
    return (int)v;
}

static double parse_double(const char *s) {
    char *end;
    double v = strtod(s, &end);
    if (*end != '\0') die("invalid float argument");
    return v;
}

static Config parse_args(int argc, char **argv) {
    Config cfg = {
        .in_path = NULL,
        .out_path = NULL,
        .sr = DEFAULT_SR,
        .channels = DEFAULT_CH,
        .max_dur_s = DEFAULT_DUR,
        .capture_preset = 0,
        .capture_device = -1,
        .session_id = -1,
    };
    int i = 1;
    while (i < argc) {
        if (strcmp(argv[i], "--sr") == 0) {
            cfg.sr = parse_int(argv[++i]);
        } else if (strcmp(argv[i], "--ch") == 0) {
            cfg.channels = parse_int(argv[++i]);
        } else if (strcmp(argv[i], "--dur") == 0) {
            cfg.max_dur_s = parse_double(argv[++i]);
        } else if (strcmp(argv[i], "--preset") == 0) {
            cfg.capture_preset = parse_int(argv[++i]);
        } else if (strcmp(argv[i], "--capture-device") == 0) {
            cfg.capture_device = parse_int(argv[++i]);
        } else if (strcmp(argv[i], "--session") == 0) {
            cfg.session_id = parse_int(argv[++i]);
        } else if (argv[i][0] == '-') {
            fprintf(stderr, "audiogate: unknown flag %s\n", argv[i]);
            exit(1);
        } else if (!cfg.in_path) {
            cfg.in_path = argv[i];
        } else if (!cfg.out_path) {
            cfg.out_path = argv[i];
        } else {
            die("too many positional arguments");
        }
        i++;
    }
    if (!cfg.in_path || !cfg.out_path) {
        die("usage: audiogate <in.pcm> <out.pcm> [--sr N] [--ch N] [--dur S] [--preset N]");
    }
    return cfg;
}

/* ------------------------------------------------------------- AAudio glue -- */

static AAudioStream *open_playback(Config *cfg) {
    int32_t sr = cfg->sr;
    int32_t channels = cfg->channels;
    AAudioStreamBuilder *b = NULL;
    AAudioStream *s = NULL;
    aaudio_result_t r;

    r = AAudio_createStreamBuilder(&b);
    if (r != AAUDIO_OK) die("AAudio_createStreamBuilder (playback)");
    AAudioStreamBuilder_setDirection(b, AAUDIO_DIRECTION_OUTPUT);
    AAudioStreamBuilder_setFormat(b, AAUDIO_FORMAT_PCM_FLOAT);
    AAudioStreamBuilder_setSampleRate(b, sr);
    AAudioStreamBuilder_setChannelCount(b, channels);
    AAudioStreamBuilder_setPerformanceMode(b, AAUDIO_PERFORMANCE_MODE_LOW_LATENCY);
    AAudioStreamBuilder_setFramesPerDataCallback(b, FRAMES_PER_BURST);
    AAudioStreamBuilder_setSharingMode(b, AAUDIO_SHARING_MODE_SHARED);
    if (cfg->session_id >= 0) {
        AAudioStreamBuilder_setSessionId(b, (int32_t)cfg->session_id);
    }

    r = AAudioStreamBuilder_openStream(b, &s);
    AAudioStreamBuilder_delete(b);
    if (r != AAUDIO_OK) {
        fprintf(stderr, "audiogate: open playback failed (%d)\n", (int)r);
        exit(1);
    }
    return s;
}

static AAudioStream *open_capture(int32_t sr, int32_t channels,
                                   int32_t preset, int32_t device_id) {
    AAudioStreamBuilder *b = NULL;
    AAudioStream *s = NULL;
    aaudio_result_t r;

    r = AAudio_createStreamBuilder(&b);
    if (r != AAUDIO_OK) die("AAudio_createStreamBuilder (capture)");
    AAudioStreamBuilder_setDirection(b, AAUDIO_DIRECTION_INPUT);
    AAudioStreamBuilder_setFormat(b, AAUDIO_FORMAT_PCM_FLOAT);
    AAudioStreamBuilder_setSampleRate(b, sr);
    AAudioStreamBuilder_setChannelCount(b, channels);
    AAudioStreamBuilder_setPerformanceMode(b, AAUDIO_PERFORMANCE_MODE_LOW_LATENCY);
    AAudioStreamBuilder_setFramesPerDataCallback(b, FRAMES_PER_BURST);
    AAudioStreamBuilder_setSharingMode(b, AAUDIO_SHARING_MODE_SHARED);
    AAudioStreamBuilder_setInputPreset(b, preset);

    if (device_id >= 0) {
        AAudioStreamBuilder_setDeviceId(b, device_id);
    }

    r = AAudioStreamBuilder_openStream(b, &s);
    AAudioStreamBuilder_delete(b);
    if (r != AAUDIO_OK) {
        fprintf(stderr, "audiogate: open capture failed (preset=%d, dev=%d, err=%d)\n",
                (int)preset, (int)device_id, (int)r);
        exit(1);
    }
    return s;
}

/* ----------------------------------------------------------- file helpers -- */

static FILE *open_input(const char *path) {
    FILE *f = fopen(path, "rb");
    if (!f) {
        fprintf(stderr, "audiogate: cannot open input %s\n", path);
        exit(1);
    }
    return f;
}

static FILE *open_output(const char *path) {
    FILE *f = fopen(path, "wb");
    if (!f) {
        fprintf(stderr, "audiogate: cannot open output %s\n", path);
        exit(1);
    }
    return f;
}

/* ------------------------------------------------------------ full-duplex -- */

static void run(Config *cfg) {
    FILE *in  = open_input(cfg->in_path);
    FILE *out = open_output(cfg->out_path);

    AAudioStream *play  = open_playback(cfg);
    AAudioStream *cap   = open_capture(cfg->sr, cfg->channels,
                                        cfg->capture_preset,
                                        cfg->capture_device);

    /* --- start streams --- */
    aaudio_result_t r;
    r = AAudioStream_requestStart(play);
    if (r != AAUDIO_OK) die("start playback");
    r = AAudioStream_requestStart(cap);
    if (r != AAUDIO_OK) die("start capture");

    /* --- drain initial capture buffer (pre-roll silence) --- */
    int32_t cap_frames = AAudioStream_getFramesPerBurst(cap);
    {
        float *dummy = (float *)calloc((size_t)cap_frames * cfg->channels, sizeof(float));
        if (dummy) {
            /* Read and discard a few bursts worth of pre-roll */
            for (int f = 0; f < 6; f++) {
                AAudioStream_read(cap, dummy, cap_frames, 1000000000LL);
            }
            free(dummy);
        }
    }

    /* --- main loop --- */
    size_t   total_out_frames = 0;
    int32_t  sample_size = (int32_t)(cfg->channels * sizeof(float));
    float   *play_buf = (float *)calloc(FRAMES_PER_BURST * cfg->channels, sizeof(float));
    float   *cap_buf  = (float *)calloc(FRAMES_PER_BURST * cfg->channels, sizeof(float));
    int      play_frames_per_burst = FRAMES_PER_BURST;
    int32_t  actual_play_fpb = AAudioStream_getFramesPerBurst(play);
    if (actual_play_fpb > 0 && actual_play_fpb < play_frames_per_burst) {
        play_frames_per_burst = actual_play_fpb;
    }

    double max_frames = cfg->max_dur_s * cfg->sr;
    int    playback_done = 0;
    int    pad_sent = 0;
    int    pad_count = 0;

    while (1) {
        /* --- feed playback --- */
        if (!playback_done) {
            size_t to_read = play_frames_per_burst * sample_size;
            size_t nread = fread(play_buf, 1, to_read, in);

            if (nread < to_read) {
                /* EOF reached — pad the rest with silence */
                size_t frames_read = nread / sample_size;
                memset(play_buf + frames_read * cfg->channels, 0,
                       (to_read - nread));
                playback_done = 1;
            }
            AAudioStream_write(play, play_buf, play_frames_per_burst, 1000000000LL);
        } else if (!pad_sent) {
            /* Send a few extra silence bursts to flush the pipeline */
            memset(play_buf, 0, play_frames_per_burst * sample_size);
            AAudioStream_write(play, play_buf, play_frames_per_burst, 1000000000LL);
            if (++pad_count > 12) pad_sent = 1;
        }

        /* --- read capture --- */
        aaudio_result_t cap_result = AAudioStream_read(cap, cap_buf,
                                                        play_frames_per_burst,
                                                        500000000LL);
        if (cap_result > 0) {
            fwrite(cap_buf, sample_size, cap_result, out);
            total_out_frames += cap_result;
        } else if (cap_result == AAUDIO_ERROR_DISCONNECTED) {
            fprintf(stderr, "audiogate: capture stream disconnected\n");
            break;
        }

        /* --- stop condition: input exhausted + enough output captured --- */
        if (playback_done && pad_sent && total_out_frames >= (size_t)max_frames) {
            break;
        }
    }

    /* --- tear down --- */
    AAudioStream_requestStop(cap);
    AAudioStream_requestStop(play);
    AAudioStream_close(cap);
    AAudioStream_close(play);

    free(play_buf);
    free(cap_buf);
    fclose(in);
    fclose(out);

    fprintf(stderr, "audiogate: captured %zu frames (%.2f s)\n",
            total_out_frames, (double)total_out_frames / cfg->sr);
}


int main(int argc, char **argv) {
    Config cfg = parse_args(argc, argv);
    run(&cfg);
    return 0;
}