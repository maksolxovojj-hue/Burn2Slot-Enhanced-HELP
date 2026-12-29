#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
set -eu
cd "$(dirname "$0")/.."
build=$(mktemp -d)
trap 'rm -rf "$build"' EXIT
# Capture a real formatReport/reviewSuite host run, without modifying the session test.
mkdir -p "$build/files/bypass" "$build/files/suite_write" "$build/files/suite_nosave"
sed '/const auto written=readFile(base+"\/"+lastReport);/a\
    for(const auto\& e:fs::directory_iterator(base)){auto n=e.path().filename().string();if(n==lastReport||(n.size()==12\&\&n.substr(0,7)=="T353000"))fs::copy_file(e.path(),fs::path(getenv("SAMPLES"))/"suite_write"/n);}
 /check(bus.saveWrites==writes\&\&bus.allSaveReads==reads\&\&bus.save==save\&\&cart.programmed\&\&cart.readback.passed\&\&lastAlert==Alert::Done\&\&/i\
        std::ofstream(fs::path(getenv("SAMPLES"))/(present?"quick_none_chip.dat":"quick_none_nochip.dat"),std::ios::binary)<<out;
 /auto compare=verifyReceipt(true);/a\
    std::ofstream(fs::path(getenv("SAMPLES"))/"compare_close.dat",std::ios::binary)<<compare;
 /assert(reportHas(verifyReceipt(true),"SESSION_SOURCE_CLOSE=PASS/a\
    std::ofstream(fs::path(getenv("SAMPLES"))/"compare_ok.dat",std::ios::binary)<<verifyReceipt(true);
 /assert(row(10).find("First mismatch:/a\
    std::ofstream(fs::path(getenv("SAMPLES"))/"compare_diff.dat",std::ios::binary)<<verifyReceipt(true);
 /assert(!cart.readback.attempted\&\&!hasRom\&\&!reportError);/a\
    std::ofstream(fs::path(getenv("SAMPLES"))/"compare_missing.dat",std::ios::binary)<<verifyReceipt(true);
 /auto noSaveSuite=readFile(base+"\/"+lastReport);/a\
    for(const auto\& e:fs::directory_iterator(base)){auto n=e.path().filename().string();if(n==lastReport||(n.size()==12\&\&n.substr(0,7)=="T353000"))fs::copy_file(e.path(),fs::path(getenv("SAMPLES"))/"suite_nosave"/n);}
 /const auto out=verifyReceipt(!manual);/a\
    std::ofstream(fs::path(getenv("SAMPLES"))/(std::string(manual?"manual":"quick")+(fail?"_error":cancel?"_cancel":"_done")+(fail\&\&cancel?"_cancel":"")+".dat"),std::ios::binary)<<out;
 /const unsigned writtenBytes=8\*/a\
    std::ofstream(fs::path(getenv("SAMPLES"))/("ee_"+std::to_string(cases)+".dat"),std::ios::binary)<<out;
 /auto partial=verifyReceipt(true);/a\
    std::ofstream(fs::path(getenv("SAMPLES"))/"partial.dat",std::ios::binary)<<partial;
 /auto reviewed=readFile(base+"\/"+lastReport);/a\
    for(const auto\& e:fs::directory_iterator(base)){auto n=e.path().filename().string();if(n==lastReport||n=="R"+lastReport.substr(1)||n==suiteName||(n.size()==12\&\&n.substr(0,7)=="T353001"))fs::copy_file(e.path(),fs::path(getenv("SAMPLES"))/n);}
 /checkStartExit(root,chosen);/a\
    for(const auto\& e:fs::directory_iterator(fs::path(root)/"exit")){auto n=e.path().filename().string();if(n=="S3530000.TXT"||n=="B3530000.TXT"||n=="R3530000.TXT"||(n.size()==12\&\&n.substr(0,7)=="T353000"))fs::copy_file(e.path(),fs::path(getenv("SAMPLES"))/"bypass"/n);}
' tests/test_session.cpp >"$build/fixture.cpp"
g++ -std=c++17 -O2 -Wall -Wextra -Werror -Wno-unused-function -Itests -Itests/host_shim -Iarm9/include arm9/source/diagnostics.cpp arm9/source/flasher.cpp arm9/source/save_test.cpp arm9/source/eeprom.cpp arm9/source/readback.cpp arm9/source/report.cpp "$build/fixture.cpp" -Wl,--wrap=open,--wrap=close,--wrap=read,--wrap=write,--wrap=fsync,--wrap=fopen,--wrap=fclose,--wrap=stat,--wrap=opendir,--wrap=closedir,--wrap=readdir,--wrap=chdir -o "$build/session"
SAMPLES="$build/files" "$build/session"
python3 -B tests/test_sd_check.py "$build/files"
python3 -B tests/test_sd_modes.py "$build/files"
python3 -B tests/test_ds_packet.py "$build/files"
g++ -std=c++17 -O2 -Wall -Wextra -Werror -Iarm9/include \
    arm9/source/diagnostics.cpp arm9/source/report.cpp tests/test_report_contract.cpp -o "$build/contract"
python3 -B tests/test_report_contract.py "$build/files" "$build/contract"
g++ -std=c++17 -O2 -Wall -Wextra -Werror -Iarm9/include \
    arm9/source/diagnostics.cpp arm9/source/report.cpp tests/test_sd_restart.cpp \
    -Wl,--wrap=stat,--wrap=open,--wrap=write,--wrap=fsync,--wrap=read,--wrap=close,--wrap=opendir,--wrap=readdir,--wrap=closedir -o "$build/restart"
"$build/restart" "$build/files" >"$build/events"
python3 -B tests/test_sd_restart.py "$build/files" "$build/events"

# Validation branch only: capture the known failing strict contract, then verify exact reproduction.
set +e
python3 -B tests/test_intake_receipts.py --fixtures "$build/files"
strict_rc=$?
set -e
echo "strict exit=$strict_rc"
[ "$strict_rc" -eq 1 ]
python3 -B tests/test_intake_receipts.py --fixtures "$build/files" --reproduce
