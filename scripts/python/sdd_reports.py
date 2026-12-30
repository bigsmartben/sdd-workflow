"""Normalize machine reports to stable test IDs and sets of observed outcomes."""

from __future__ import annotations

import re

from data_contracts import load_strict_json_bytes

FORMATS = ("junit-xml", "cargo", "cargo-json", "flutter-machine", "unittest", "test-json")
_STATUSES = {"PASSED", "FAILED", "SKIPPED"}


def _record(results, name, status):
    if not isinstance(name, str) or not name.strip() or status not in _STATUSES:
        raise ValueError("Expected an identified test with a terminal status.")
    results.setdefault(name, set()).add(status)


def _events(raw, *, flutter=False):
    for line in raw.splitlines():
        if line.strip():
            event = load_strict_json_bytes(line)
            # Flutter multiplexes tool notifications with Dart test events.
            if (
                flutter
                and isinstance(event, list)
                and event
                and all(isinstance(item, dict) and item.get("event") == "test.startedProcess" for item in event)
            ):
                continue
            if not isinstance(event, dict):
                raise ValueError("Expected a JSON event object.")
            yield event


def _cargo_text(raw, results):
    """Stable libtest pretty output. Require a matching summary for every suite."""
    counts = None
    for line in raw.decode("utf-8").splitlines():
        if match := re.fullmatch(r"running (\d+) tests?", line):
            if counts is not None:
                raise ValueError("Incomplete Cargo suite.")
            counts = {"ok": 0, "FAILED": 0, "ignored": 0}
            total = int(match[1])
        elif match := re.fullmatch(r"test (.+?) \.\.\. (ok|FAILED|ignored)(?:, .*)?", line):
            if counts is None:
                raise ValueError("Missing Cargo suite header.")
            counts[match[2]] += 1
            _record(
                results,
                match[1].removesuffix(" - should panic"),
                {"ok": "PASSED", "FAILED": "FAILED", "ignored": "SKIPPED"}[match[2]],
            )
        elif match := re.fullmatch(r"test result: (ok|FAILED)\. (\d+) passed; (\d+) failed; (\d+) ignored; .*", line):
            if (
                counts is None
                or sum(counts.values()) != total
                or list(counts.values()) != list(map(int, match.groups()[1:]))
                or (match[1] == "FAILED") != bool(counts["FAILED"])
            ):
                raise ValueError("Inconsistent Cargo test counts.")
            counts = None
    if counts is not None:
        raise ValueError("Missing final Cargo summary.")


def _cargo(raw, results):
    pending = set()
    complete = False
    suite_counts = {"ok": 0, "failed": 0, "ignored": 0}
    expected_total = None
    for row in _events(raw):
        kind, event = row["type"], row["event"]
        if kind == "test":
            complete = False
            if event == "started":
                pending.add(row["name"])
            elif event != "timeout":
                pending.discard(row["name"])
                mapped = {"ok": "PASSED", "failed": "FAILED", "ignored": "SKIPPED"}[event]
                suite_counts[event] += 1
                _record(results, row["name"], mapped)
        elif kind == "suite":
            if event == "started":
                if pending:
                    raise ValueError("Incomplete Cargo tests.")
                complete = False
                suite_counts = {"ok": 0, "failed": 0, "ignored": 0}
                tc = row.get("test_count")
                if tc is not None and (type(tc) is not int or tc < 0):
                    raise ValueError("Invalid Cargo suite test_count.")
                expected_total = tc
                continue
            complete = event in ("ok", "failed")
            if not complete:
                raise ValueError(f"Unknown Cargo suite event: {event!r}")
            if pending:
                raise ValueError("Incomplete Cargo tests.")
            if expected_total is not None and sum(suite_counts.values()) != expected_total:
                raise ValueError("Inconsistent Cargo suite test_count.")
            for key, count_key in (("passed", "ok"), ("failed", "failed"), ("ignored", "ignored")):
                if key in row and row[key] != suite_counts[count_key]:
                    raise ValueError("Inconsistent Cargo JSON suite counts.")
            if (event == "failed") != bool(suite_counts["failed"]):
                raise ValueError("Cargo reported an unaccounted suite status.")
            suite_counts = {"ok": 0, "failed": 0, "ignored": 0}
            expected_total = None
        elif kind != "bench":
            raise ValueError(f"Unsupported Cargo JSON event type: {kind!r}")
    if not complete:
        raise ValueError("Missing final Cargo suite event.")


def _flutter(raw, results):
    names, done, errors = {}, {}, set()
    complete = None
    for row in _events(raw, flutter=True):
        kind = row["type"]
        if kind == "testStart":
            test = row["test"]
            if test["id"] in names:
                raise ValueError("Duplicate Flutter test start.")
            names[test["id"]] = test["name"]
        elif kind == "testDone":
            if row["testID"] in done:
                raise ValueError("Duplicate Flutter test result.")
            done[row["testID"]] = row
        elif kind == "error":
            errors.add(row["testID"])
        elif kind == "done":
            complete = row["success"]
    if type(complete) is not bool or names.keys() != done.keys() or not errors <= names.keys():
        raise ValueError("Incomplete Flutter event stream.")
    for key, event in done.items():
        if key in errors or event["result"] in ("failure", "error"):
            status = "FAILED"
        elif event["result"] != "success":
            raise ValueError("Unknown Flutter test outcome.")
        elif event.get("hidden"):
            continue
        else:
            status = "SKIPPED" if event.get("skipped") else "PASSED"
        _record(results, names[key], status)
    if complete == any("FAILED" in s for s in results.values()):
        raise ValueError("Inconsistent Flutter completion event.")


def _unittest(raw, results):
    # python -m unittest -v writes its text report to stderr.
    text = raw.decode("utf-8").replace("\r\n", "\n")
    cases = re.findall(
        r"^\S+ \(([^)\n]+)\)(?:\n[^\n]*)? \.\.\. (ok|FAIL|ERROR|skipped[^\n]*|expected failure|unexpected success)$",
        text,
        re.MULTILINE,
    )
    totals = re.findall(r"^Ran (\d+) tests? in ", text, re.MULTILINE)
    outcome = re.search(r"^(OK|FAILED)(?: \([^\n]+\))?\s*\Z", text, re.MULTILINE)
    if not outcome or len(totals) != 1 or int(totals[0]) != len(cases):
        raise ValueError("Expected complete unittest verbose output.")
    for name, result in cases:
        status = "PASSED" if result == "ok" else "SKIPPED" if result.startswith(("skipped", "expected")) else "FAILED"
        _record(results, name, status)
    if (outcome[1] == "FAILED") != any("FAILED" in s for s in results.values()):
        raise ValueError("Inconsistent unittest result.")


def parse(raw: bytes, report_format: str, junit) -> dict[str, set[str]]:
    if report_format == "junit-xml":
        return junit(raw)
    results: dict[str, set[str]] = {}
    try:
        if report_format == "test-json":
            doc = load_strict_json_bytes(raw)
            for row in doc["cases"]:
                _record(results, row["test_id"], row["status"])
        elif report_format == "cargo":
            _cargo_text(raw, results)
        elif report_format == "cargo-json":
            _cargo(raw, results)
        elif report_format == "flutter-machine":
            _flutter(raw, results)
        elif report_format == "unittest":
            _unittest(raw, results)
        else:
            raise ValueError(f"Unsupported report format: {report_format!r}")
    except (TypeError, KeyError, IndexError) as exc:
        raise ValueError(f"Invalid {report_format} test data: {exc}") from exc
    if not results:
        raise ValueError("Missing per-test results.")
    return results
