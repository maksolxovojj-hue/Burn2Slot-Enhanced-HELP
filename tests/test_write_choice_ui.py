#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""#306, M06-05a: standalone UI layout contract for roadmap r12.

This is a synthetic 32x19 cell mock, not a DS emulator or firmware change.
It models the future backup-ready view and the transitional unavailable view.
No input admission, filesystem, cartridge access or write permission.
The font repertoire follows arm9/include/text_screen.h::glyph; widths count
display cells, not UTF-8 bytes. Only the lower screen carries the prompts.
"""
from dataclasses import dataclass
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

COLS, ROWS = 32, 19
PROMPTS = {
    "RU": {
        "navigation": "A: папка B: вверх START: выход",
        "warning": "Игра и SAVE будут стёрты!",
        "direct": "L+A: запись без копии",
        "ready": "A: копия ROM/SAVE + запись",
        "unavailable": "A: копия пока недоступна",
        "blocked": "СТОП: нет резервной копии",
        "test": "Только тестовый NOR и SRAM",
    },
    "EN": {
        "navigation": "A: folder B: up START: cancel",
        "warning": "Game and SAVE will be erased!",
        "direct": "L+A: write without backup",
        "ready": "A: ROM/SAVE backup + write",
        "unavailable": "A: backup unavailable",
        "blocked": "STOP: backup unavailable",
        "test": "Test NOR and SRAM only",
    },
}


def supported(c):
    value = ord(c)
    return 32 <= value < 127 or 0x410 <= value <= 0x44F or value in (0x401, 0x451)


def cell_line(text):
    if not isinstance(text, str) or len(text) > COLS or not all(map(supported, text)):
        raise ValueError("text does not fit the supported screen cells")
    return text.ljust(COLS)


@dataclass(frozen=True)
class Frame:
    lower: tuple
    top_visible: bool


class PickerMock:
    """The view is available before any selection; SELECT does not move it."""

    def __init__(self, language, backup_available, lower_only):
        self.language = language
        self.backup_available = backup_available
        self.lower_only = lower_only
        self.backup_denied = False

    def frame(self):
        t = PROMPTS[self.language]
        rows = [cell_line("fat:/GAMES"), cell_line(t["navigation"])]
        # Stress the entire allocated list (rows 2..14) independently of names.
        rows += [cell_line(f"  TEST{i:02d}.GBA") for i in range(13)]
        rows += [cell_line(t["test"]), cell_line(t["warning"]), cell_line(t["direct"])]
        status = ("blocked" if self.backup_denied else
                  "ready" if self.backup_available else "unavailable")
        rows.append(cell_line(t[status]))
        if len(rows) != ROWS:
            raise ValueError("bad frame geometry")
        return Frame(tuple(rows), not self.lower_only)

    def select_screen(self):
        self.lower_only = not self.lower_only

    def request_backup_unavailable(self):
        # View-only feedback; this mock cannot start an actual operation.
        if self.backup_available:
            raise ValueError("not the unavailable state")
        self.backup_denied = True


class WriteChoiceUi(unittest.TestCase):
    def assert_visible(self, frame, language, available, denied=False):
        # Independent explicit acceptance oracle, not read from PROMPTS.
        self.assertEqual(len(frame.lower), 19)
        self.assertTrue(all(len(line) == 32 for line in frame.lower))
        self.assertTrue(all(supported(c) for line in frame.lower for c in line))
        rows = tuple(line.rstrip() for line in frame.lower)
        if language == "RU":
            self.assertIn("B: вверх", rows[1])
            self.assertIn("START: выход", rows[1])
            self.assertEqual(rows[16], "Игра и SAVE будут стёрты!")
            self.assertEqual(rows[17], "L+A: запись без копии")
            self.assertEqual(rows[18], "СТОП: нет резервной копии" if denied else
                             "A: копия ROM/SAVE + запись" if available else "A: копия пока недоступна")
        else:
            self.assertIn("B: up", rows[1])
            self.assertIn("START: cancel", rows[1])
            self.assertEqual(rows[16], "Game and SAVE will be erased!")
            self.assertEqual(rows[17], "L+A: write without backup")
            self.assertEqual(rows[18], "STOP: backup unavailable" if denied else
                             "A: ROM/SAVE backup + write" if available else "A: backup unavailable")
        # A full page must not scroll/overwrite the prompts.
        self.assertEqual(rows[2], "  TEST00.GBA")
        self.assertEqual(rows[14], "  TEST12.GBA")

    def test_before_selection_both_languages_and_states(self):
        for language in ("RU", "EN"):
            for available in (False, True):
                for lower_only in (False, True):
                    with self.subTest(language=language, available=available, lower_only=lower_only):
                        mock = PickerMock(language, available, lower_only)
                        visible = mock.frame()
                        self.assertEqual(visible.top_visible, not lower_only)
                        self.assert_visible(visible, language, available)
                        for _ in range(3):
                            mock.select_screen()
                            newer = mock.frame()
                            self.assertNotEqual(newer.top_visible, visible.top_visible)
                            self.assertEqual(newer.lower, visible.lower)
                            self.assert_visible(newer, language, available)
                            visible = newer

    def test_unavailable_backup_keeps_warning_and_back(self):
        for language in ("RU", "EN"):
            mock = PickerMock(language, False, True)
            before = mock.frame()
            self.assert_visible(before, language, False)
            mock.request_backup_unavailable()
            after = mock.frame()
            self.assertEqual(before.lower[:18], after.lower[:18])
            self.assert_visible(after, language, False, denied=True)
            mock.select_screen()
            self.assertEqual(mock.frame().lower, after.lower)
            self.assert_visible(mock.frame(), language, False, denied=True)

    def test_screen_cells_and_cyrillic(self):
        self.assertEqual(len(cell_line("Я" * 32)), 32)
        self.assertEqual(len(("Я" * 32).encode("utf-8")), 64)
        self.assertEqual(cell_line("Ёё Ая"), "Ёё Ая".ljust(32))
        for text in ("Я" * 33, "A" * 33, "A → B", "A\nB", "A\x1b"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                cell_line(text)

    def test_negative_controls(self):
        for language in ("RU", "EN"):
            for available in (False, True):
                correct = PickerMock(language, available, True).frame()
                # Lost warning, missing A/L+A, hidden footer, clipped width,
                # or row overwritten by the file list must all fail.
                for row, value in (
                    (16, " " * 32), (17, " " * 32), (18, " " * 32),
                    (1, " " * 32), (16, correct.lower[16][:-1]),
                    (17, cell_line("TEST13.GBA")), (16, "?" * 32)
                ):
                    altered = list(correct.lower)
                    altered[row] = value
                    with self.subTest(language=language, available=available, row=row), \
                            self.assertRaises(AssertionError):
                        self.assert_visible(Frame(tuple(altered), False), language, available)
                with self.assertRaises(AssertionError):
                    self.assert_visible(Frame(correct.lower[:15], False), language, available)
                wrong_availability = PickerMock(language, not available, True).frame()
                with self.assertRaises(AssertionError):
                    self.assert_visible(wrong_availability, language, available)


# Optional real 609 regression, using the actual picker and actual cell renderer
# with a scripted keyboard/display shim. Separate from the forward layout
# mock above; intentionally fails to compile on old bases without QuickChoice.
# No SDK or Slot-2 access; all file fixtures are created in a temporary directory.
CURRENT_AUDIT = r'''
#include <array>
#include <cassert>
#include <cstdarg>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <string>
#include <vector>
#include "text_screen.h"
#include "file_browse.cpp"
namespace fs = std::filesystem;
static std::array<uint16_t, b2sui::Cols*b2sui::Rows> map;
static b2sui::Screen bottom{map.data()};
static bool ru, lower;
static unsigned index_, key, framesChecked, toggles;
static const unsigned sequence[]={0,KEY_DOWN,0,KEY_A,0,KEY_SELECT,0,KEY_START};
static void expectRow(unsigned row,const char *text){
    uint16_t cells[b2sui::Cols*b2sui::Rows];
    b2sui::Screen expected{cells};
    b2sui::clear(expected); b2sui::render(expected,text);
    assert(expected.y==0&&expected.x<=32);
    for(unsigned x=0;x<32;++x)assert(map[row*32+x]==cells[x]);
}
static void verifyFooter(bool denied){
    expectRow(15,ru?"Только тестовый NOR и SRAM":"Test NOR and SRAM only");
    expectRow(16,ru?"Игра и SAVE будут стёрты!":"Game and SAVE will be erased!");
    expectRow(17,ru?"L+A: запись без копии":"L+A: write without backup");
    expectRow(18,denied?(ru?"СТОП: нет резервной копии":"STOP: backup unavailable"):
                        (ru?"A: копия пока недоступна":"A: backup unavailable"));
    expectRow(1,ru?"A: папка  B: вверх  START: выход":"A: folder  B: up  START: cancel");
    ++framesChecked;
}
const char* tr(const char*r,const char*e){return ru?r:e;}
int printBottom(const char*fmt,...){
    char buffer[4096];
    va_list ap; va_start(ap,fmt);
    int n=vsnprintf(buffer,sizeof(buffer),fmt,ap); va_end(ap);
    assert(n>=0&&n<(int)sizeof(buffer)); b2sui::render(bottom,buffer); return n;
}
void scanKeys(){
    assert(index_<sizeof(sequence)/sizeof(sequence[0]));
    verifyFooter(index_>=4);
    key=sequence[index_++];
}
unsigned keysDown(){return key;}
unsigned keysDownRepeat(){return key;}
unsigned keysHeld(){return key;}
void swiWaitForVBlank(){}
bool pmMainLoop(){return true;}
void toggleScreens(){lower=!lower;++toggles;}
int main(){
    for(unsigned i=0;i<16;++i)std::ofstream("PROBE"+std::to_string(100+i)+".GBA")<<"x";
    for(bool language:{false,true})for(bool macro:{false,true}){
        ru=language;lower=macro;index_=key=0;
        b2sui::clear(bottom);
        auto choice=b2se::QuickChoice::Direct;
        auto path=browseForFile({".gba"},1024,false,true,&choice);
        assert(path.empty()&&choice==b2se::QuickChoice::None);
        assert(index_==8&&lower!=macro);
    }
    printf("PASS actual 609 picker/render: %u frame checks, %u SELECT toggles; fresh A without L refused/no path, 4 RU/EN display modes (mock hardware).\n",framesChecked,toggles);
}
'''


def audit_current(source_root):
    root = Path(source_root).resolve()
    with TemporaryDirectory(prefix="b2s-choice-ui-") as directory:
        work = Path(directory)
        harness = work / "audit.cpp"
        harness.write_text(CURRENT_AUDIT, encoding="utf-8")
        executable = work / "audit"
        subprocess.run(
            ["g++", "-std=c++17", "-O2", "-Wall", "-Wextra", "-Werror",
             "-I", str(root / "tests/picker_shim"), "-I", str(root / "arm9/include"),
             "-I", str(root / "arm9/source"), str(harness), "-o", str(executable)],
            check=True,
        )
        fixture = work / "files"
        fixture.mkdir()
        subprocess.run([str(executable)], cwd=fixture, check=True)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--audit-current":
        audit_current(sys.argv[2])
    else:
        unittest.main()
