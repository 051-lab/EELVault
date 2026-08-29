#include <cstdlib>
#include <fstream>
#include <iostream>
#include <string>
#include <vector>

#if defined(REF_CHANNELX)
#include "ChannelX.h"
using Processor = ChannelX;
#elif defined(REF_TOTAPE9)
#include "ToTape9.h"
using Processor = ToTape9;
#elif defined(REF_SRSLY3)
#include "Srsly3.h"
using Processor = Srsly3;
#elif defined(REF_X2BUSS)
#include "X2Buss.h"
using Processor = X2Buss;
#else
#error Select a reference processor.
#endif

int main(int argc, char** argv) {
    if (argc != 4 + kNumParameters) {
        std::cerr << "usage: render_reference SR IN.raw OUT.raw PARAM...\n";
        return 2;
    }
    const float sample_rate = std::stof(argv[1]);
    std::ifstream input(argv[2], std::ios::binary | std::ios::ate);
    if (!input) return 3;
    const auto bytes = input.tellg();
    if (bytes < 0 || bytes % (2 * static_cast<std::streamoff>(sizeof(float))) != 0) return 4;
    input.seekg(0);
    std::vector<float> interleaved(static_cast<std::size_t>(bytes) / sizeof(float));
    input.read(reinterpret_cast<char*>(interleaved.data()), bytes);
    const std::size_t frames = interleaved.size() / 2;
    std::vector<float> left(frames), right(frames), out_left(frames), out_right(frames);
    for (std::size_t i = 0; i < frames; ++i) {
        left[i] = interleaved[i * 2];
        right[i] = interleaved[i * 2 + 1];
    }

    std::srand(1);
    Processor processor(nullptr);
    processor.setSampleRate(sample_rate);
    for (int i = 0; i < kNumParameters; ++i) processor.setParameter(i, std::stof(argv[4 + i]));
    for (std::size_t i = 0; i < frames; ++i) {
        float* inputs[] = {left.data() + i, right.data() + i};
        float* outputs[] = {out_left.data() + i, out_right.data() + i};
        processor.processReplacing(inputs, outputs, 1);
    }

    for (std::size_t i = 0; i < frames; ++i) {
        interleaved[i * 2] = out_left[i];
        interleaved[i * 2 + 1] = out_right[i];
    }
    std::ofstream output(argv[3], std::ios::binary);
    output.write(reinterpret_cast<const char*>(interleaved.data()), static_cast<std::streamsize>(interleaved.size() * sizeof(float)));
    return output ? 0 : 5;
}
