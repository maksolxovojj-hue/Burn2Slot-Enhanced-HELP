#!/usr/bin/env python3
"""M06-05b: independent HOST model of the OLD backup pair required by A.

No files/cartridges are read or written. Digests and identities represent
evidence from independent capture and verified reopen, not trusted user input.
A VERIFIED result proves only this prerequisite, never permission to program.
Run: python3 tests/test_backup_pair_contract.py
"""
from dataclasses import dataclass, replace
from enum import Enum, auto
from itertools import product
import unittest


class Storage(Enum):
    SEPARATE = auto()
    ABSENT = auto()    # independently established for OLD game/board
    BATTERYLESS = auto()  # inside the complete old NOR image
    UNKNOWN = auto()


class Kind(Enum):
    ROM = auto()
    SAVE = auto()


class Decision(Enum):
    STOP_A = auto()
    BACKUP_VERIFIED = auto()


@dataclass(frozen=True)
class Identity:
    board: str
    generation: int
    session: str
    operation: str
    old_rom_id: str
    profile: str
    layout: str


@dataclass(frozen=True)
class Extent:
    size: int
    crc32: int


@dataclass(frozen=True)
class OldEvidence:
    identity: Identity
    storage: Storage
    storage_proven: bool
    rom: Extent    # full expected physical old ROM extent incl. Batteryless
    save: Extent | None
    complete_rom_extent_proven: bool = True


@dataclass(frozen=True)
class Receipt:
    kind: Kind
    identity: Identity
    file_id: str   # canonical file identity in this model (FAT case-insensitive)
    reopened: Extent
    closed: bool = True
    read_complete: bool = True
    exact_eof: bool = True
    fresh_file: bool = True


def matches(receipt, kind, binding, extent):
    return (receipt is not None and extent is not None and extent.size > 0
            and 0 <= extent.crc32 <= 0xffffffff
            and receipt.kind is kind and receipt.identity == binding
            and bool(receipt.file_id) and receipt.fresh_file
            and receipt.closed and receipt.read_complete and receipt.exact_eof
            and receipt.reopened == extent)


def decide(current, old, rom, save, new_game_none):
    """Even a new game with None/0 cannot eliminate protection of OLD data."""
    if (old.identity != current or not old.storage_proven or
            not old.complete_rom_extent_proven or old.storage is Storage.UNKNOWN):
        return Decision.STOP_A
    if not matches(rom, Kind.ROM, current, old.rom):
        return Decision.STOP_A
    if old.storage is Storage.SEPARATE:
        if not matches(save, Kind.SAVE, current, old.save):
            return Decision.STOP_A
        if rom.file_id.casefold() == save.file_id.casefold():
            return Decision.STOP_A
    elif old.storage in (Storage.ABSENT, Storage.BATTERYLESS):
        if old.save is not None or save is not None:
            return Decision.STOP_A
    else:
        return Decision.STOP_A
    return Decision.BACKUP_VERIFIED


CURRENT = Identity("board-A", 7, "session-3", "backup-2",
                   "old-ROM", "profile-X", "layout-Y")
ROM_EXTENT = Extent(16 * 1024 * 1024, 0x12345678)
SAVE_EXTENT = Extent(32 * 1024, 0x87654321)
ROM = Receipt(Kind.ROM, CURRENT, "OLD.GBA", ROM_EXTENT)
SAVE = Receipt(Kind.SAVE, CURRENT, "OLD.SAV", SAVE_EXTENT)


def old_for(storage):
    return OldEvidence(CURRENT, storage, storage != Storage.UNKNOWN,
                       ROM_EXTENT, SAVE_EXTENT if storage == Storage.SEPARATE else None)


class PairContractTests(unittest.TestCase):
    def check(self, old, rom, save, wanted, current=CURRENT):
        # New None and non-None must have identical old-data obligations.
        for new_none in (False, True):
            with self.subTest(storage=old.storage, new_none=new_none):
                self.assertIs(decide(current, old, rom, save, new_none), wanted)

    def test_positive_paths(self):
        self.check(old_for(Storage.SEPARATE), ROM, SAVE, Decision.BACKUP_VERIFIED)
        for storage in (Storage.ABSENT, Storage.BATTERYLESS):
            self.check(old_for(storage), ROM, None, Decision.BACKUP_VERIFIED)

    def test_incomplete_or_swapped(self):
        old = old_for(Storage.SEPARATE)
        for rom, save in ((None, SAVE), (ROM, None), (SAVE, ROM), (ROM, ROM),
                          (ROM, replace(SAVE, file_id="old.gba"))):
            self.check(old, rom, save, Decision.STOP_A)
        for storage in (Storage.ABSENT, Storage.BATTERYLESS):
            self.check(old_for(storage), None, None, Decision.STOP_A)
            self.check(old_for(storage), ROM, SAVE, Decision.STOP_A)
            self.check(replace(old_for(storage), save=SAVE_EXTENT), ROM, None, Decision.STOP_A)

    def test_each_identity_component_and_receipt_integrity(self):
        old = old_for(Storage.SEPARATE)
        for field in ("board", "generation", "session", "operation",
                      "old_rom_id", "profile", "layout"):
            value = 6 if field == "generation" else "different"
            stale = replace(CURRENT, **{field: value})
            self.check(old, replace(ROM, identity=stale), SAVE, Decision.STOP_A)
            self.check(old, ROM, replace(SAVE, identity=stale), Decision.STOP_A)
            self.check(old, ROM, SAVE, Decision.STOP_A, current=stale)
            # Two agreeing stale receipts must still fail the live binding.
            self.check(replace(old, identity=stale), replace(ROM, identity=stale),
                       replace(SAVE, identity=stale), Decision.STOP_A)
        for receipt, extent in ((ROM, ROM_EXTENT), (SAVE, SAVE_EXTENT)):
            variants = [replace(receipt, **{f: False}) for f in
                        ("closed", "read_complete", "exact_eof", "fresh_file")]
            variants += [replace(receipt, file_id=""),
                         replace(receipt, reopened=replace(extent, size=extent.size - 1)),
                         replace(receipt, reopened=replace(extent, size=extent.size + 1)),
                         replace(receipt, reopened=replace(extent, crc32=extent.crc32 ^ 1))]
            for damaged in variants:
                self.check(old, damaged if receipt == ROM else ROM,
                           damaged if receipt == SAVE else SAVE, Decision.STOP_A)

    def test_unknown_or_unproven_old_storage(self):
        for storage in Storage:
            old = old_for(storage)
            save = SAVE if storage is Storage.SEPARATE else None
            for prop in ("storage_proven", "complete_rom_extent_proven"):
                self.check(replace(old, **{prop: False}), ROM, save, Decision.STOP_A)
        self.check(replace(old_for(Storage.UNKNOWN), storage_proven=True),
                   ROM, None, Decision.STOP_A)
        self.check(replace(old_for(Storage.SEPARATE), save=Extent(0, 0)),
                   ROM, replace(SAVE, reopened=Extent(0, 0)), Decision.STOP_A)

    def test_matrix(self):
        # Independent expected outcomes are defined by these deliberately
        # categorized fixtures; labels do not call matches() or decide().
        rom_cases = [(ROM, True), (None, False), (SAVE, False),
                     (replace(ROM, exact_eof=False), False),
                     (replace(ROM, reopened=replace(ROM_EXTENT, size=1)), False),
                     (replace(ROM, identity=replace(CURRENT, session="old")), False)]
        save_cases = [(SAVE, "valid"), (None, "absent"), (ROM, "bad"),
                      (replace(SAVE, exact_eof=False), "bad"),
                      (replace(SAVE, reopened=replace(SAVE_EXTENT, crc32=0)), "bad"),
                      (replace(SAVE, identity=replace(CURRENT, operation="old")), "bad"),
                      (replace(SAVE, file_id="old.gba"), "bad")]
        count = 0
        for storage, (rom, rom_ok), (save, save_case), proven, full, fresh, new_none in product(
                Storage, rom_cases, save_cases, (False, True), (False, True),
                (False, True), (False, True)):
            old = replace(old_for(storage), storage_proven=proven,
                          complete_rom_extent_proven=full)
            current = CURRENT if fresh else replace(CURRENT, generation=8)
            expected_save = {Storage.SEPARATE: "valid", Storage.ABSENT: "absent",
                             Storage.BATTERYLESS: "absent"}.get(storage)
            valid = (rom_ok and proven and full and fresh
                     and expected_save == save_case)
            expected = Decision.BACKUP_VERIFIED if valid else Decision.STOP_A
            self.assertIs(decide(current, old, rom, save, new_none), expected)
            count += 1
        self.assertEqual(count, 2688)


if __name__ == "__main__":
    unittest.main(verbosity=2)
