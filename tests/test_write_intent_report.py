#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""#309, M06-05a: synthetic QuickWrite result/report contract, roadmap r12.

Not a parser for 606/609 TXT, backup implementation, physical verification,
or authorization to write. Backup PASS is supplied by the independently
validated old ROM+SAVE pair (#307), not inferred from new ROM requirements.
A report records the explicit intent and separate outcomes; a successful
backup remains evidence even if programming or verification later fails.
"""
from dataclasses import dataclass, replace
from enum import Enum, auto
from itertools import product
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile


class Intent(Enum):
    BACKUP = auto()
    DISCARD = auto()


class Stage(Enum):
    BACKUP = auto()
    WRITE = auto()
    VERIFY = auto()


class Status(Enum):
    NOT_RUN = auto()
    PASS = auto()
    FAIL = auto()
    CANCELLED = auto()
    SKIP_BY_USER = auto()
    PARTIAL = auto()
    STALE = auto()
    INVALID = auto()


@dataclass(frozen=True)
class Operation:
    session: str
    target: str
    source: str


@dataclass(frozen=True)
class Request:
    operation: Operation
    intent: Intent


@dataclass(frozen=True)
class Evidence:
    operation: Operation
    stage: Stage
    status: Status


@dataclass(frozen=True)
class Result:
    intent: Intent
    backup: Status
    write: Status
    verify: Status
    overall: Status


def known(operation):
    return isinstance(operation, Operation) and all(
        isinstance(token, str) and bool(token.strip())
        for token in (operation.session, operation.target, operation.source)
    )


def outcome(operation, stage, evidence):
    if evidence is None:
        return Status.NOT_RUN
    if not (
        isinstance(evidence, Evidence) and known(evidence.operation)
        and evidence.stage is stage and evidence.status in
        (Status.PASS, Status.FAIL, Status.CANCELLED, Status.NOT_RUN, Status.PARTIAL,
         Status.SKIP_BY_USER)
    ):
        return Status.INVALID
    if evidence.operation != operation:
        return Status.STALE
    if evidence.status is Status.SKIP_BY_USER and stage is not Stage.BACKUP:
        return Status.INVALID
    return evidence.status


def summarize(request, backup=None, write=None, verify=None, *, cancelled=False):
    if (not isinstance(request, Request) or not known(request.operation)
            or not isinstance(request.intent, Intent) or type(cancelled) is not bool):
        return Result(None, Status.INVALID, Status.INVALID, Status.INVALID, Status.INVALID)
    intent = request.intent
    b, w, v = (outcome(request.operation, stage, evidence) for stage, evidence in
               zip((Stage.BACKUP, Stage.WRITE, Stage.VERIFY), (backup, write, verify)))
    acceptable_backup = (Status.PASS if intent is Intent.BACKUP else Status.SKIP_BY_USER)
    statuses = (b, w, v)

    # Keep the local evidence fields; only the aggregate refuses contradictions.
    if Status.INVALID in statuses:
        result = Status.INVALID
    elif Status.STALE in statuses:
        result = Status.STALE
    elif (intent is Intent.BACKUP and b is Status.SKIP_BY_USER
          or intent is Intent.DISCARD and b not in (Status.NOT_RUN, Status.SKIP_BY_USER)
          or (b is not acceptable_backup and (w is not Status.NOT_RUN or v is not Status.NOT_RUN))
          or (w is not Status.PASS and v is not Status.NOT_RUN)):
        result = Status.INVALID
    elif Status.FAIL in statuses:
        result = Status.FAIL
    elif cancelled or Status.CANCELLED in statuses:
        result = Status.CANCELLED
    elif b is acceptable_backup and w is Status.PASS and v is Status.PASS:
        result = Status.PASS
    else:
        result = Status.PARTIAL
    return Result(intent, b, w, v, result)


class WriteIntentReport(unittest.TestCase):
    operation = Operation("synthetic-session-2", "target-A", "new-image-A")

    def evidence(self, stage, status, operation=None):
        return Evidence(self.operation if operation is None else operation, stage, status)

    def result(self, intent, b, w, v, cancelled=False, implementation=summarize):
        return implementation(Request(self.operation, intent),
                              self.evidence(Stage.BACKUP, b),
                              self.evidence(Stage.WRITE, w),
                              self.evidence(Stage.VERIFY, v), cancelled=cancelled)

    def assert_matrix(self, implementation):
        # Independent truth table for PASS; the implementation must never
        # turn any other outcome into a successful operation.
        backup_options = (Status.NOT_RUN, Status.PASS, Status.FAIL, Status.CANCELLED,
                          Status.PARTIAL, Status.SKIP_BY_USER)
        phase_options = (Status.NOT_RUN, Status.PASS, Status.FAIL, Status.CANCELLED,
                         Status.PARTIAL)
        for intent, b, w, v, cancelled in product(
                Intent, backup_options, phase_options, phase_options, (False, True)):
            actual = self.result(intent, b, w, v, cancelled, implementation)
            good_with_backup = intent is Intent.BACKUP and b is Status.PASS
            good_without_backup = intent is Intent.DISCARD and b is Status.SKIP_BY_USER
            expected = (good_with_backup or good_without_backup) and (
                w is Status.PASS and v is Status.PASS and not cancelled
            )
            self.assertEqual(actual.overall is Status.PASS, expected,
                             (intent, b, w, v, cancelled, actual))
            # The request and validated facts must remain independent.
            self.assertEqual((actual.intent, actual.backup, actual.write, actual.verify),
                             (intent, b, w, v))

    def test_independent_matrix(self):
        # 2 * 6 * 5 * 5 * 2 = 600 combinations.
        self.assert_matrix(summarize)

    def test_explicit_status_table(self):
        rows = (
            (Intent.BACKUP, Status.PASS, Status.PASS, Status.PASS, False, Status.PASS),
            (Intent.DISCARD, Status.SKIP_BY_USER, Status.PASS, Status.PASS, False, Status.PASS),
            (Intent.BACKUP, Status.NOT_RUN, Status.NOT_RUN, Status.NOT_RUN, False, Status.PARTIAL),
            (Intent.BACKUP, Status.FAIL, Status.NOT_RUN, Status.NOT_RUN, False, Status.FAIL),
            (Intent.BACKUP, Status.CANCELLED, Status.NOT_RUN, Status.NOT_RUN, True, Status.CANCELLED),
            (Intent.BACKUP, Status.SKIP_BY_USER, Status.PASS, Status.PASS, False, Status.INVALID),
            (Intent.BACKUP, Status.NOT_RUN, Status.PASS, Status.PASS, False, Status.INVALID),
            (Intent.DISCARD, Status.FAIL, Status.PASS, Status.PASS, False, Status.INVALID),
            (Intent.DISCARD, Status.PASS, Status.PASS, Status.PASS, False, Status.INVALID),
            (Intent.DISCARD, Status.NOT_RUN, Status.PASS, Status.PASS, False, Status.INVALID),
            (Intent.BACKUP, Status.PASS, Status.FAIL, Status.NOT_RUN, False, Status.FAIL),
            (Intent.BACKUP, Status.PASS, Status.CANCELLED, Status.NOT_RUN, True, Status.CANCELLED),
            (Intent.BACKUP, Status.PASS, Status.PASS, Status.FAIL, False, Status.FAIL),
            (Intent.DISCARD, Status.SKIP_BY_USER, Status.PASS, Status.PARTIAL, False, Status.PARTIAL),
            (Intent.DISCARD, Status.SKIP_BY_USER, Status.PASS, Status.PASS, True, Status.CANCELLED),
            (Intent.BACKUP, Status.PASS, Status.PASS, Status.PASS, True, Status.CANCELLED),
            (Intent.BACKUP, Status.PASS, Status.FAIL, Status.PASS, False, Status.INVALID),
        )
        for intent, b, w, v, cancelled, expected in rows:
            with self.subTest(intent=intent, b=b, w=w, v=v, cancelled=cancelled):
                self.assertEqual(self.result(intent, b, w, v, cancelled).overall, expected)

    def test_no_export_receipt_for_explicit_discard(self):
        # This field says that export was explicitly skipped, not that a backup
        # existed; neither a successful backup claim nor an export ID is needed.
        req = Request(self.operation, Intent.DISCARD)
        w = self.evidence(Stage.WRITE, Status.PASS)
        v = self.evidence(Stage.VERIFY, Status.PASS)
        self.assertEqual(summarize(req, self.evidence(Stage.BACKUP, Status.SKIP_BY_USER), w, v),
                         Result(Intent.DISCARD, Status.SKIP_BY_USER, Status.PASS, Status.PASS, Status.PASS))
        self.assertEqual(summarize(req, None, w, v).overall, Status.INVALID)
        self.assertEqual(summarize(req, self.evidence(Stage.BACKUP, Status.FAIL), w, v).overall,
                         Status.INVALID)

    def test_stale_or_wrong_stage_cannot_borrow_pass(self):
        stages = (Stage.BACKUP, Stage.WRITE, Stage.VERIFY)
        for intent in Intent:
            good = [self.evidence(s, Status.PASS) for s in stages]
            if intent is Intent.DISCARD:
                good[0] = replace(good[0], status=Status.SKIP_BY_USER)
            req = Request(self.operation, intent)
            for field in range(3):
                for stale in (replace(self.operation, session="previous"),
                              replace(self.operation, target="target-B"),
                              replace(self.operation, source="new-image-B")):
                    inputs = list(good)
                    inputs[field] = replace(inputs[field], operation=stale)
                    result = summarize(req, *inputs)
                    expected = [x.status for x in good]
                    expected[field] = Status.STALE
                    self.assertEqual(result, Result(intent, *expected, Status.STALE))
                inputs = list(good)
                inputs[field] = replace(inputs[field], stage=stages[(field+1)%3])
                self.assertEqual(summarize(req, *inputs).overall, Status.INVALID)
                inputs = list(good)
                inputs[field] = replace(inputs[field], status="PASS")
                self.assertEqual(summarize(req, *inputs).overall, Status.INVALID)
            self.assertEqual(summarize(replace(req, intent=None), *good).overall, Status.INVALID)
            self.assertEqual(summarize(req, *good, cancelled="false").overall, Status.INVALID)
            self.assertEqual(summarize(replace(req, operation=replace(self.operation, session=" ")),
                                       *good).overall, Status.INVALID)

    def test_mutants_rejected(self):
        def bypass_missing_backup(req, *fields, **kw):
            result = summarize(req, *fields, **kw)
            if req.intent is Intent.BACKUP and result.write is Status.PASS and result.verify is Status.PASS:
                return replace(result, overall=Status.PASS)
            return result

        def mistake_skipped_for_verified(req, *fields, **kw):
            result = summarize(req, *fields, **kw)
            if result.backup is Status.SKIP_BY_USER:
                return replace(result, backup=Status.PASS)
            return result

        def ignore_verify(req, *fields, **kw):
            result = summarize(req, *fields, **kw)
            if result.write is Status.PASS and not kw["cancelled"]:
                return replace(result, overall=Status.PASS)
            return result

        def forget_backup_after_failure(req, *fields, **kw):
            result = summarize(req, *fields, **kw)
            if result.backup is Status.PASS and result.write is Status.FAIL:
                return replace(result, backup=Status.FAIL)
            return result

        def ignore_cancel(req, *fields, **kw):
            return summarize(req, *fields, cancelled=False)

        for mutant in (bypass_missing_backup, mistake_skipped_for_verified,
                       ignore_verify, forget_backup_after_failure, ignore_cancel):
            with self.subTest(mutant=mutant.__name__), self.assertRaises(AssertionError):
                self.assert_matrix(mutant)


def audit_609(source_root, fixture):
    """Optional RED reproducer against actual 609 analyzer, NOT in default tests.

    fixture: quick_done.dat emitted by tests/run_sd_check.sh's FakeBus session
    capture. Both B/R are synthetic; no real ROM or SAVE. Resealing checks only
    internal consistency, not authenticity. Exit 1 on any false success.
    """
    sys.path.insert(0, str(Path(source_root).resolve() / "tools"))
    from B2S_SD_Check import audit, crc, render

    raw = Path(fixture).read_bytes()
    if (not raw.startswith(b"Burn2Slot Enhanced v0.6.9 ")
            or b"\nSESSION_mode=quick_write\n" not in raw
            or b"\nQUICK_choice=DISCARD\n" not in raw
            or b"\nQUICK_backup=SKIP_BY_USER\n" not in raw
            or b"\nSESSION_checks=PASS\n" not in raw):
        raise ValueError("expected actual healthy 609 direct QuickWrite HOST fixture")

    def sealed(data):
        body = data.split(b"BODY_CRC32=")[0]
        return body + b"BODY_CRC32=" + crc(body).encode() + b"\nREPORT_END\n"

    controls = (
        ("missing choice", b"QUICK_choice=DISCARD\n", b""),
        ("missing backup", b"QUICK_backup=SKIP_BY_USER\n", b""),
        ("A with skipped backup", b"QUICK_choice=DISCARD", b"QUICK_choice=BACKUP"),
        ("discard with failed backup", b"QUICK_backup=SKIP_BY_USER", b"QUICK_backup=FAIL"),
        ("unknown choice", b"QUICK_choice=DISCARD", b"QUICK_choice=UNKNOWN"),
        ("unknown backup", b"QUICK_backup=SKIP_BY_USER", b"QUICK_backup=UNKNOWN"),
    )
    names = ("B6090098.TXT", "R6090098.TXT")
    red = []
    with TemporaryDirectory(prefix="b2s-quick-intent-") as directory:
        zip_path = Path(directory) / "reports.zip"

        def run(data):
            with ZipFile(zip_path, "w") as archive:
                for name in names:
                    archive.writestr(name, data)
            return audit(zip_path)

        good = run(raw)
        if good["errors"] or not all(good["reports"][n]["quick_consistent"]
                                     and good["reports"][n]["quick_result"] == "PASS"
                                     for n in names):
            raise AssertionError("healthy direct HOST fixture rejected")
        print("PASS healthy direct 609 HOST control")
        for label, old, new in controls:
            bad = run(sealed(raw.replace(old, new, 1)))
            info = bad["reports"][names[0]]
            if info["txt_integrity"] != "PASS":
                raise AssertionError("invalid CRC reseal fixture")
            # Correct handling may preserve the raw write result for diagnostics,
            # but must mark both reports inconsistent and refuse a successful
            # summary. The on-disk CRC itself is intentionally still valid.
            accepted = any(n not in bad["errors"] or bad["reports"][n]["quick_consistent"]
                           for n in names)
            print(("RED" if accepted else "PASS"), label, "quick_result=", info["quick_result"],
                  "quick_consistent=", info["quick_consistent"], "errors=", bad["errors"])
            if accepted:
                red.append(label)
                print(next((line for line in render(bad).splitlines()
                            if "автоматическая запись:" in line), ""))
    print(f"Actual 609 analyzer: {len(red)}/{len(controls)} contradictions incorrectly accepted")
    return 1 if red else 0


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--audit-609":
        sys.exit(audit_609(sys.argv[2], sys.argv[3]))
    else:
        unittest.main()
