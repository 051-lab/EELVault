#pragma once

#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstring>

using VstInt32 = std::int32_t;
using audioMasterCallback = void*;

constexpr int kVstMaxProgNameLen = 24;
constexpr int kVstMaxParamStrLen = 32;
constexpr int kVstMaxProductStrLen = 64;
constexpr int kVstMaxVendorStrLen = 64;

enum VstPlugCategory { kPlugCategEffect = 1 };

class AudioEffect {
public:
    virtual ~AudioEffect() = default;
};

class AudioEffectX : public AudioEffect {
public:
    AudioEffectX(audioMasterCallback, int, int) {}
    void setNumInputs(int) {}
    void setNumOutputs(int) {}
    void setUniqueID(unsigned long) {}
    void canProcessReplacing() {}
    void canDoubleReplacing() {}
    void programsAreChunks(bool) {}
    void setSampleRate(float value) { sample_rate_ = value; }
    float getSampleRate() const { return sample_rate_; }

private:
    float sample_rate_ = 44100.0f;
};

inline void vst_strncpy(char* dst, const char* src, int size) {
    if (size <= 0) return;
    std::strncpy(dst, src, static_cast<std::size_t>(size));
    dst[size - 1] = '\0';
}

inline void float2string(float value, char* text, int size) {
    std::snprintf(text, static_cast<std::size_t>(size), "%.6g", value);
}

inline void int2string(int value, char* text, int size) {
    std::snprintf(text, static_cast<std::size_t>(size), "%d", value);
}
