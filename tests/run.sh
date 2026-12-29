#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
build="$(mktemp -d)"
trap 'rm -rf "$build"' EXIT
g++ -std=c++17 -O2 -Wall -Wextra -Werror -Iarm9/include arm9/source/diagnostics.cpp arm9/source/flasher.cpp arm9/source/save_test.cpp arm9/source/eeprom.cpp arm9/source/report.cpp tests/test_core.cpp -o "$build/test_core"
"$build/test_core"
g++ -std=c++17 -O2 -Wall -Wextra -Werror -Iarm9/include tests/test_text.cpp -o "$build/test_text"
"$build/test_text"
g++ -std=c++17 -O2 -Wall -Wextra -Werror -Iarm9/include tests/test_menu.cpp -o "$build/test_menu"
"$build/test_menu"
g++ -std=c++17 -O2 -Wall -Wextra -Werror -Itests/picker_shim -Iarm9/include arm9/source/file_browse.cpp tests/test_picker.cpp -Wl,--wrap=chdir -Wl,--wrap=opendir -Wl,--wrap=readdir -Wl,--wrap=closedir -o "$build/test_picker"
"$build/test_picker"
g++ -std=c++17 -O2 -Wall -Wextra -Werror -Iarm9/include arm9/source/diagnostics.cpp arm9/source/flasher.cpp arm9/source/save_test.cpp arm9/source/eeprom.cpp arm9/source/readback.cpp tests/test_readback.cpp -Wl,--wrap=fgetc -o "$build/test_readback"
"$build/test_readback"
g++ -std=c++17 -O2 -Wall -Wextra -Werror -Iarm9/include arm9/source/diagnostics.cpp arm9/source/report.cpp tests/test_sd.cpp -o "$build/test_sd"
"$build/test_sd"
sh tests/run_session.sh "$@"
g++ -std=c++17 -O2 -Wall -Wextra -Werror -Iarm9/include arm9/source/diagnostics.cpp arm9/source/report.cpp tests/test_storage_faults.cpp -Wl,--wrap=read,--wrap=write,--wrap=close,--wrap=fsync,--wrap=open,--wrap=opendir,--wrap=readdir,--wrap=closedir -o "$build/faults"
"$build/faults"
sh tests/run_review_chain.sh
sh tests/run_write_gates.sh
sh tests/run_nor_strategy.sh
sh tests/run_rom_snapshot.sh
sh tests/run_write_source.sh

# Validation branch only: exercise the new standalone test without changing the PR runner.
g++ -std=c++17 -O2 -Wall -Wextra -Werror -Iarm9/include arm9/source/diagnostics.cpp arm9/source/flasher.cpp arm9/source/save_test.cpp arm9/source/eeprom.cpp arm9/source/readback.cpp tests/test_readback_bounds.cpp -o "$build/test_readback_bounds"
"$build/test_readback_bounds"
