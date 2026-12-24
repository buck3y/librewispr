// Runs one small language model that tidies dictation.
#pragma once

#include <atomic>
#include <chrono>
#include <cstdint>
#include <string>
#include <vector>

struct llama_model;
struct llama_context;
struct llama_vocab;

class Writer {
public:
    /** Opens the library made for this processor, out of these names or paths. Returns the one it chose, or "". */
    static std::string choose(const std::vector<std::string> & libraries);

    Writer() = default;
    ~Writer();
    Writer(const Writer &) = delete;
    Writer & operator=(const Writer &) = delete;

    bool open(const std::string & file, int threads);

    /** Reads the instructions ahead of time, so that write() can start with what was said. */
    bool prepare(const std::string & system);

    /**
     * The model's answer to what was said, always its likeliest words. `more`: instructions for this time only.
     * False when it failed, ran into `most` tokens, or would take longer than `budget_ms`.
     */
    bool write(const std::string & system, const std::string & more, const std::string & user, int most, int64_t budget_ms, std::string & answer);

    /** Ends a write() that is running, from any thread. */
    void stop() { stopping = true; }

    /** For measuring: how many words to guess at once at most, and whether to guess fewer after a mistake. */
    int most_guesses = 12;
    bool careful = true;

    struct Stats {
        int read = 0;      // tokens
        int written = 0;
        int guessed = 0;   // of those written, how many were guessed right ahead of time
        int steps = 0;
        double read_ms = 0;
        double write_ms = 0;
        const char * why = "";
    } stats;

private:
    using Clock = std::chrono::steady_clock;
    std::vector<int32_t> tokens(const std::string & text, bool special) const;
    bool decode(const std::vector<int32_t> & some, bool all);
    bool fail(const char * why);

    llama_model * model = nullptr;
    llama_context * context = nullptr;
    const llama_vocab * vocab = nullptr;
    int32_t at = 0;                 // tokens in the model's memory
    int ahead = 0;                  // how many it can be made to forget again
    std::string prepared;           // the instructions that `after` has read
    std::vector<uint8_t> after;     // the model's memory right after reading them
    int32_t after_at = 0;
    std::atomic<bool> stopping{false};
    Clock::time_point deadline = Clock::time_point::max();
};
