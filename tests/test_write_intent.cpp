// SPDX-License-Identifier: GPL-3.0-or-later
// Standalone HOST: no DS, ROM, SAVE, file picker, write gate or bus calls.
// g++ -std=c++17 -Wall -Wextra -Werror -Iarm9/include tests/test_write_intent.cpp -o /tmp/b2s-write-intent
// /tmp/b2s-write-intent
// --trace: one whitespace-separated line of decimal abstract masks per new
// picker; outputs one 0=None, 1=Backup, 2=Discard digit per sample.
#include "write_intent.h"
#include <array>
#include <cstdlib>
#include <iostream>
#include <sstream>
#include <string>
#include <type_traits>
#include <vector>

using namespace b2se::write_intent;

static unsigned checks = 0;
static void check(bool ok, const char* what) {
    ++checks;
    if (!ok) {
        std::cerr << "FAIL " << what << '\n';
        std::exit(1);
    }
}

static void trace(std::initializer_list<Keys> keys,
                  std::initializer_list<Intent> expected) {
    FileChoice picker;
    check(keys.size() == expected.size(), "trace length");
    auto want = expected.begin();
    for (Keys k : keys) check(picker.sample(k) == *want++, "trace event");
}

static constexpr Intent N = Intent::None, C = Intent::Backup, D = Intent::Discard;
static constexpr std::array<Keys, 4> stops{B, Start, Removed, Error};
static constexpr std::array<Keys, 9> conflicts{Up, Down, Right, Left, Select, R, X, Y, Other};

static void focused() {
    static_assert(!std::is_copy_constructible<FileChoice>::value, "one-shot copy");
    for (Keys old : {Keys(A), Keys(L), Keys(A | L)}) {
        trace({old, A | L, 0, A}, {N, N, N, C});
    }
    trace({0, L, A | L}, {N, N, D});
    trace({0, A | L}, {N, D});
    trace({0, A, A | L, 0, A}, {N, C, N, N, N});
    trace({0, A | L, A, 0, A | L}, {N, D, N, N, N});
    trace({0, L, L, L, 0, A}, {N, N, N, N, N, C});

    for (Keys k : stops)
        trace({0, k | A | L, 0, A}, {N, N, N, N});
    for (Keys k : conflicts)
        trace({0, k | A | L, A | L, 0, A}, {N, N, N, N, C});
    trace({0, Keys(1u << 31) | A, A, 0, A | L}, {N, N, N, N, D});

    FileChoice picker;
    check(picker.state() == State::WaitRelease, "initial wait");
    check(picker.sample(0) == N && picker.state() == State::Armed, "release arms");
    check(picker.sample(L) == N && picker.state() == State::Armed, "L preserves arm");
    picker.selectionChanged();
    check(picker.state() == State::WaitRelease, "new file invalidates");
    check(picker.sample(A | L) == N, "no carried chord across selection");
    check(picker.sample(0) == N, "release on new file");
    check(picker.sample(A | L) == D && picker.state() == State::Finished, "fresh chord");
    picker.selectionChanged();
    check(picker.sample(0) == N && picker.sample(A) == N, "change cannot reopen terminal");
    FileChoice cancelled;
    check(cancelled.sample(Error) == N, "error cancels");
    cancelled.selectionChanged();
    check(cancelled.sample(0) == N && cancelled.sample(A | L) == N, "terminal error");
}

// Independent table over input equivalence classes, then actual all-mask
// coverage at all three reachable states. The table is also exercised by
// the Python spec using --trace (separate differential run).
enum Category { Neutral, Shoulder, Backup, Discard, Conflict, Stop };
struct Row { State next; Intent intent; };
constexpr Row oracle[3][6] = {
    {{State::Armed,N}, {State::WaitRelease,N}, {State::WaitRelease,N},
     {State::WaitRelease,N}, {State::WaitRelease,N}, {State::Finished,N}},
    {{State::Armed,N}, {State::Armed,N}, {State::Finished,C},
     {State::Finished,D}, {State::WaitRelease,N}, {State::Finished,N}},
    {{State::Finished,N}, {State::Finished,N}, {State::Finished,N},
     {State::Finished,N}, {State::Finished,N}, {State::Finished,N}}
};
static Category category(Keys mask) {
    if (mask == 0) return Neutral;
    if (mask == L) return Shoulder;
    if (mask == A) return Backup;
    if (mask == (A | L)) return Discard;
    for (Keys k : stops) if (mask & k) return Stop;
    return Conflict;
}

static void matrix() {
    for (State initial : {State::WaitRelease, State::Armed, State::Finished}) {
        for (Keys mask = 0; mask < (1u << 15); ++mask) {
            FileChoice p;
            if (initial != State::WaitRelease) p.sample(0);
            if (initial == State::Finished) p.sample(A);
            const auto row = oracle[static_cast<unsigned>(initial)][category(mask)];
            check(p.sample(mask) == row.intent, "matrix intent");
            check(p.state() == row.next, "matrix state");
        }
    }
}

static int streamTraces() {
    std::string line;
    while (std::getline(std::cin, line)) {
        std::istringstream in(line);
        FileChoice picker;
        Keys mask;
        while (in >> mask) std::cout << static_cast<unsigned>(picker.sample(mask));
        if (!in.eof()) return 2;
        std::cout << '\n';
    }
    return 0;
}

int main(int argc, char** argv) {
    if (argc == 2 && std::string(argv[1]) == "--trace") return streamTraces();
    if (argc != 1) return 2;
    focused();
    matrix();
    std::cout << "PASS #305: " << checks
              << " checks; 98304 state/input combinations; no write authorization\n";
}
