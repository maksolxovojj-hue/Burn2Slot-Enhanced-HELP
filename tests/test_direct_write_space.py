#!/usr/bin/env python3
"""M06-05a independent HOST contract; no cartridge, real SD or firmware calls.

Capacity states for the OLD backup are supplied by a separate planner (#220).
Report capacity is separate: a late report failure cannot undo an admitted
operation, nor may it become a successful overall result. A known shared SD
fault blocks admission. This is not a new firmware report-reservation policy.
Run: python3 tests/test_direct_write_space.py
"""
from dataclasses import dataclass, replace
from enum import Enum, auto
from itertools import product
import unittest


class Choice(Enum):
    BACKUP = auto()  # A
    DIRECT = auto()  # explicit L+A


class Space(Enum):
    ENOUGH = auto()
    SHORT = auto()
    UNKNOWN = auto()


@dataclass(frozen=True)
class Inputs:
    choice: Choice = Choice.BACKUP
    backup_space: Space = Space.ENOUGH
    report_space: Space = Space.ENOUGH
    source_ok: bool = True
    sd_ok: bool = True
    same_board: bool = True
    save_supported: bool = True
    geometry_ok: bool = True
    fresh_choice: bool = True
    backup_verified: bool = True
    readback_ok: bool = True
    report_io_ok: bool = True


@dataclass(frozen=True)
class Trace:
    choice: Choice
    source_reads: int = 0
    reservations: int = 0
    backup_attempts: int = 0
    admissions: int = 0
    report_attempts: int = 0
    passed: bool = False


def evaluate(i):
    """Counts are abstract events, not flash commands or byte counts."""
    t = Trace(i.choice)
    if not (i.sd_ok and i.same_board and i.save_supported and
            i.geometry_ok and i.fresh_choice):
        return t
    t = replace(t, source_reads=1)
    if not i.source_ok:
        return t
    if i.choice is Choice.BACKUP:
        t = replace(t, reservations=1)
        if i.backup_space is not Space.ENOUGH:
            return t
        t = replace(t, backup_attempts=1)
        if not i.backup_verified:
            return t
    elif i.choice is not Choice.DIRECT:
        return t
    t = replace(t, admissions=1, report_attempts=1)
    return replace(t, passed=(i.readback_ok and i.report_io_ok and
                              i.report_space is Space.ENOUGH))


def expected(i):
    """Independent closed-form oracle, including trace invariant."""
    gates = all((i.sd_ok, i.same_board, i.save_supported,
                 i.geometry_ok, i.fresh_choice))
    read = int(gates)
    ready = gates and i.source_ok
    a = i.choice == Choice.BACKUP
    reserve = int(ready and a)
    copy = int(reserve and i.backup_space == Space.ENOUGH)
    admitted = int(ready and (not a or (copy and i.backup_verified)))
    success = bool(admitted and i.readback_ok and i.report_io_ok and
                   i.report_space == Space.ENOUGH)
    return Trace(i.choice, read, reserve, copy, admitted, admitted, success)


class ContractTests(unittest.TestCase):
    def test_positive_controls_and_separation(self):
        self.assertEqual(evaluate(Inputs()), Trace(Choice.BACKUP, 1, 1, 1, 1, 1, True))
        for space in Space:
            with self.subTest(backup_space=space):
                direct = Inputs(choice=Choice.DIRECT, backup_space=space,
                                backup_verified=False)
                self.assertEqual(evaluate(direct), Trace(Choice.DIRECT, 1, 0, 0, 1, 1, True))
                if space != Space.ENOUGH:
                    self.assertEqual(evaluate(Inputs(backup_space=space)),
                                     Trace(Choice.BACKUP, 1, 1, 0, 0, 0, False))

    def test_shared_gates_and_late_failure(self):
        for choice in Choice:
            for field in ("source_ok", "sd_ok", "same_board", "save_supported",
                          "geometry_ok", "fresh_choice"):
                with self.subTest(choice=choice, gate=field):
                    result = evaluate(replace(Inputs(choice=choice), **{field: False}))
                    self.assertEqual(result.admissions, 0)
                    self.assertFalse(result.passed)
                    self.assertEqual(result.choice, choice)
            for result in (evaluate(Inputs(choice=choice, report_space=Space.SHORT)),
                           evaluate(Inputs(choice=choice, report_io_ok=False)),
                           evaluate(Inputs(choice=choice, readback_ok=False))):
                self.assertEqual(result.admissions, 1)
                self.assertEqual(result.report_attempts, 1)
                self.assertFalse(result.passed)

    def test_matrix(self):
        count = 0
        for choice, backup, report, *flags in product(
                Choice, Space, Space, *([(False, True)] * 9)):
            i = Inputs(choice, backup, report, *flags)
            self.assertEqual(evaluate(i), expected(i), msg=repr(i))
            count += 1
        self.assertEqual(count, 9216)

    def test_negative_controls(self):
        """Intentional broken traces must disagree with the oracle."""
        cases = (
            (Inputs(backup_space=Space.SHORT), Trace(Choice.BACKUP, 1, 1, 0, 1, 1, True)),
            (Inputs(choice=Choice.DIRECT, backup_space=Space.SHORT),
             Trace(Choice.DIRECT, 1, 1, 0, 0, 0, False)),
            (Inputs(choice=Choice.DIRECT, same_board=False),
             Trace(Choice.DIRECT, 1, 0, 0, 1, 1, True)),
            (Inputs(backup_verified=False), Trace(Choice.DIRECT, 1, 0, 0, 1, 1, True)),
            (Inputs(choice=Choice.DIRECT, report_io_ok=False),
             Trace(Choice.DIRECT, 1, 0, 0, 1, 1, True)),
        )
        for i, bad in cases:
            self.assertNotEqual(bad, expected(i), msg=repr(i))
            self.assertNotEqual(bad, evaluate(i), msg=repr(i))


if __name__ == "__main__":
    unittest.main(verbosity=2)
