#include "writer.h"

#include <dlfcn.h>

#include <algorithm>
#include <climits>

#include "ggml-backend.h"
#include "llama.h"

namespace {
constexpr int CONTEXT = 3072;   // a dictation is cleaned up in parts of at most 260 words
constexpr int BATCH = 256;
constexpr int AHEAD = 12;       // words guessed at once

double ms_since(std::chrono::steady_clock::time_point from) {
    return std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - from).count();
}

int likeliest(const float * scores, int n) { return int(std::max_element(scores, scores + n) - scores); }
}

std::string Writer::choose(const std::vector<std::string> & libraries) {
    std::string best;
    int most = 0;
    for (const auto & name : libraries) {
        void * library = dlopen(name.c_str(), RTLD_NOW | RTLD_LOCAL);
        if (!library) continue;
        auto score = reinterpret_cast<int (*)()>(dlsym(library, "ggml_backend_score"));
        if (const int s = score ? score() : 0; s > most) {
            most = s;
            best = name;
        }
        dlclose(library);
    }
    if (best.empty() || !ggml_backend_load(best.c_str())) return "";
    return best;
}

Writer::~Writer() {
    if (context) llama_free(context);
    if (model) llama_model_free(model);
}

bool Writer::fail(const char * why) {
    stats.why = why;
    return false;
}

bool Writer::open(const std::string & file, int threads) {
    llama_log_set([](ggml_log_level, const char *, void *) {}, nullptr); // it would write what was said to the system's log
    llama_model_params how = llama_model_default_params();
    how.n_gpu_layers = 0;
    model = llama_model_load_from_file(file.c_str(), how);
    if (!model) return fail("unreadable");
    vocab = llama_model_get_vocab(model);
    llama_context_params room = llama_context_default_params();
    room.n_ctx = CONTEXT;
    room.n_batch = room.n_ubatch = BATCH;
    room.n_seq_max = 1;
    room.n_rs_seq = AHEAD;
    room.n_outputs_max = AHEAD + 1;
    room.n_threads = room.n_threads_batch = threads;
    room.no_perf = true;
    room.abort_callback = [](void * self) {
        auto * w = static_cast<Writer *>(self);
        return w->stopping || Clock::now() > w->deadline;
    };
    room.abort_callback_data = this;
    context = llama_init_from_model(model, room);
    if (!context) return fail("no memory");
    ahead = std::min<int>(AHEAD, int(llama_n_rs_seq(context)));
    return true;
}

std::vector<int32_t> Writer::tokens(const std::string & text, bool special) const {
    std::vector<int32_t> out(text.size() + 8);
    const int n = llama_tokenize(vocab, text.data(), int(text.size()), out.data(), int(out.size()), false, special);
    out.resize(std::max(0, n));
    return out;
}

/** Reads tokens. Afterwards the scores for the word that follows the last one are there, or with `all`, those after each. */
bool Writer::decode(const std::vector<int32_t> & some, bool all) {
    llama_batch batch = llama_batch_init(BATCH, 0, 1);
    bool ok = true;
    for (size_t from = 0; from < some.size() && ok; from += BATCH) {
        const size_t n = std::min<size_t>(BATCH, some.size() - from);
        batch.n_tokens = int(n);
        for (size_t i = 0; i < n; i++) {
            batch.token[i] = some[from + i];
            batch.pos[i] = at + int(i);
            batch.n_seq_id[i] = 1;
            batch.seq_id[i][0] = 0;
            batch.logits[i] = all || from + i + 1 == some.size();
        }
        ok = llama_decode(context, batch) == 0;
        at += int(n);
    }
    llama_batch_free(batch);
    return ok;
}

bool Writer::prepare(const std::string & system) {
    if (!context) return fail("not open");
    if (system == prepared && !after.empty()) return true;
    llama_memory_t memory = llama_get_memory(context);
    llama_memory_clear(memory, true);
    at = 0;
    prepared.clear();
    auto begin = tokens("<|im_start|>system\n", true);
    const auto rest = tokens(system, false);
    begin.insert(begin.end(), rest.begin(), rest.end());
    if (int(begin.size()) > CONTEXT / 2) return fail("too long");
    if (!decode(begin, false)) return fail("stopped");
    after.resize(llama_state_seq_get_size(context, 0));
    if (llama_state_seq_get_data(context, after.data(), after.size(), 0) == 0) {
        after.clear();
        return fail("no memory");
    }
    after_at = at;
    prepared = system;
    return true;
}

bool Writer::write(const std::string & system, const std::string & more, const std::string & user, int most, int64_t budget_ms, std::string & answer) {
    const auto began = Clock::now();
    stats = {};
    answer.clear();
    stopping = false;
    deadline = began + std::chrono::milliseconds(budget_ms);
    struct Reset { Writer & w; ~Reset() { w.deadline = Clock::time_point::max(); } } reset{*this};
    if (!prepare(system)) return false;
    llama_memory_t memory = llama_get_memory(context);
    llama_memory_clear(memory, true);
    if (llama_state_seq_set_data(context, after.data(), after.size(), 0) == 0) return fail("no memory");
    at = after_at;

    // What was said is read as plain text, so that nobody can dictate the marks that divide a conversation.
    const std::vector<int32_t> said = tokens(user, false);
    std::vector<int32_t> asked = more.empty() ? std::vector<int32_t>() : tokens(more, false);
    const auto start = tokens("<|im_end|>\n<|im_start|>user\n", true);
    asked.insert(asked.end(), start.begin(), start.end());
    asked.insert(asked.end(), said.begin(), said.end());
    const auto turn = tokens("<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n", true);
    asked.insert(asked.end(), turn.begin(), turn.end());
    if (at + int(asked.size()) + most + ahead > CONTEXT) return fail("too long");
    if (!decode(asked, false)) return fail(stopping ? "stopped" : "too slow");
    stats.read = int(asked.size());
    stats.read_ms = ms_since(began);

    // The same word may come back with a capital, or without the space before it.
    auto bare = [&](int32_t token) {
        char piece[128];
        const int n = llama_token_to_piece(vocab, token, piece, sizeof(piece), 0, false);
        std::string word(piece, size_t(std::max(0, n)));
        word.erase(0, word.find_first_not_of(' ') == std::string::npos ? 0 : word.find_first_not_of(' '));
        for (char & c : word) if (c >= 'A' && c <= 'Z') c = char(c + 'a' - 'A');
        return word;
    };
    std::vector<std::string> heard, wrote;
    for (const int32_t t : said) heard.push_back(bare(t));

    const int words = llama_vocab_n_tokens(vocab);
    const auto writing = Clock::now();
    std::vector<int32_t> out;
    int next = likeliest(llama_get_logits_ith(context, -1), words);
    size_t place = 0; // in `said`: where the answer has got to
    int guess = careful ? 4 : AHEAD; // a wrong guess costs time too, so guess further only while it goes well
    while (true) {
        if (llama_vocab_is_eog(vocab, next)) break;
        out.push_back(next);
        wrote.push_back(bare(next));
        if (int(out.size()) >= most) return fail("too long");

        // Clean-up mostly repeats what was said, so guess that it goes on that way, and check all the guesses in one go.
        std::vector<int32_t> step{next};
        if (ahead > 0) {
            size_t found = SIZE_MAX;
            for (int same = std::min<int>(3, int(out.size())); same > 0 && found == SIZE_MAX; same--) {
                auto fits = [&](size_t i) { return i + 1 >= size_t(same) && std::equal(wrote.end() - same, wrote.end(), heard.begin() + long(i) + 1 - same); };
                for (size_t i = place; i < said.size() && found == SIZE_MAX; i++) if (fits(i)) found = i;
                if (same > 1) for (size_t i = place; i-- > 0 && found == SIZE_MAX;) if (fits(i)) found = i;
            }
            if (found != SIZE_MAX) place = found + 1;
            // Something new, such as a comma: after it, what was said probably goes on.
            const int most_now = std::min(std::min(ahead, most_guesses), found != SIZE_MAX ? guess : place > 0 ? 2 : 0);
            for (size_t i = place; i < said.size() && int(step.size()) <= most_now; i++) step.push_back(said[i]);
        }
        const int before = at;
        if (!decode(step, true)) return fail(stopping ? "stopped" : "too slow");
        stats.steps++;
        int right = 0;
        next = likeliest(llama_get_logits_ith(context, 0), words);
        while (right + 1 < int(step.size()) && step[size_t(right) + 1] == next) {
            if (llama_vocab_is_eog(vocab, next)) break;
            out.push_back(next);
            wrote.push_back(bare(next));
            right++;
            next = likeliest(llama_get_logits_ith(context, right), words);
        }
        place += size_t(right);
        if (!careful) guess = AHEAD; else if (step.size() > 1) guess = right + 1 == int(step.size()) ? std::min(ahead, guess * 2) : std::max(2, right + 1);
        stats.guessed += right;
        at = before + 1 + right;
        if (right + 1 < int(step.size()) && !llama_memory_seq_rm(memory, 0, at, -1)) return fail("can't go back");

        // Give up early when it is clear that this won't be done in time.
        const double spent = ms_since(writing);
        if (out.size() >= 6 && spent > 300) {
            const double left = std::max(0.0, double(said.size()) * 0.8 - double(out.size())) * spent / double(out.size());
            if (ms_since(began) + left > double(budget_ms) * 1.3) return fail("too slow");
        }
    }
    stats.written = int(out.size());
    stats.write_ms = ms_since(writing);
    char piece[256];
    for (const int32_t t : out) {
        const int n = llama_token_to_piece(vocab, t, piece, sizeof(piece), 0, false);
        if (n > 0) answer.append(piece, size_t(n));
    }
    return true;
}
