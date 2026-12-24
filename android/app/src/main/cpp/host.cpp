// For trying the writer on a computer: requests on standard input, answers on standard output.
//   writer MODEL THREADS LIBRARY... < requests
// A request is SYSTEM 0x1f MORE 0x1f USER 0x1f MOST 0x1f BUDGET 0x1e. An answer is WHY 0x1f TEXT 0x1f NUMBERS 0x1e.
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <iostream>
#include <sstream>

#include "writer.h"

int main(int count, char ** words) {
    if (count < 4) return 2;
    std::cerr << Writer::choose(std::vector<std::string>(words + 3, words + count)) << "\n";
    Writer writer;
    const auto from = std::chrono::steady_clock::now();
    if (!writer.open(words[1], std::stoi(words[2]))) {
        std::cerr << writer.stats.why << "\n";
        return 1;
    }
    std::cerr << "open after " << std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now() - from).count() << " ms\n";
    if (const char * n = std::getenv("GUESSES")) writer.most_guesses = std::stoi(n);
    writer.careful = !std::getenv("CARELESS");
    std::string request;
    while (std::getline(std::cin, request, '\x1e')) {
        std::vector<std::string> parts;
        std::stringstream all(request);
        for (std::string part; std::getline(all, part, '\x1f');) parts.push_back(part);
        if (parts.size() < 5) break;
        std::string answer;
        const bool ok = writer.write(parts[0], parts[1], parts[2], std::stoi(parts[3]), std::stoll(parts[4]), answer);
        const auto & s = writer.stats;
        std::printf("%s\x1f%s\x1f%d %.0f %d %.0f %d %d\x1e", ok ? "ok" : s.why, answer.c_str(), s.read, s.read_ms, s.written, s.write_ms, s.guessed, s.steps);
        std::fflush(stdout);
    }
}
