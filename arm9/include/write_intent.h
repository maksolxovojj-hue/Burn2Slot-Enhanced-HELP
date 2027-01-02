// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <cstdint>

namespace b2se {
namespace write_intent {

// Abstract, DS-independent frame bits; NOT libnds key constants.
// The adapter must preserve every active key (including unknown/extra keys)
// and deliver cancellation/removal/error and selection changes before use.
using Keys = std::uint32_t;
enum Key : Keys {
    A = 1u << 0, L = 1u << 1, B = 1u << 2, Start = 1u << 3,
    Removed = 1u << 4, Error = 1u << 5,
    Up = 1u << 6, Down = 1u << 7, Right = 1u << 8, Left = 1u << 9,
    Select = 1u << 10, R = 1u << 11, X = 1u << 12, Y = 1u << 13,
    Other = 1u << 14
};

// A request, never permission to perform active diagnosis or programming.
enum class Intent : std::uint8_t { None, Backup, Discard };
enum class State : std::uint8_t { WaitRelease, Armed, Finished };

class FileChoice {
public:
    constexpr FileChoice() = default;
    FileChoice(const FileChoice&) = delete;
    FileChoice& operator=(const FileChoice&) = delete;

    constexpr State state() const { return state_; }

    // Changing the highlighted ROM/directory invalidates pending consent.
    // Call instead of sampling keys on the change frame; then observe a new
    // neutral sample. A completed/cancelled picker stays terminal.
    constexpr void selectionChanged() {
        if (state_ != State::Finished) state_ = State::WaitRelease;
    }

    // One sample per frame for one current file. No navigation repeat or
    // key-down-only filtering: a full release is meaningful. L alone never
    // arms a fresh picker; after release it may precede the fresh A.
    constexpr Intent sample(Keys held) {
        if (state_ == State::Finished) return Intent::None;
        if (held & (B | Start | Removed | Error)) {
            state_ = State::Finished;
            return Intent::None;
        }
        if (held == 0) {
            state_ = State::Armed;
            return Intent::None;
        }
        if (state_ == State::Armed && (held == A || held == (A | L))) {
            state_ = State::Finished;
            return held == A ? Intent::Backup : Intent::Discard;
        }
        if (held != L) state_ = State::WaitRelease;
        return Intent::None;
    }

private:
    State state_ = State::WaitRelease;
};

} // namespace write_intent
} // namespace b2se
