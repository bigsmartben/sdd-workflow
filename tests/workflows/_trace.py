"""Behavior traces for the bundled ``sdd`` workflow (issue #132 before/after parity).

Every test that drives the bundled ``sdd`` workflow in-process records the
Harness-visible sequence (issued requests, gates and their choices, run
statuses) plus the internal validate sequence. The baseline in
``golden/sdd-traces.json`` was recorded from workflow 5.0.0 before the
decision-table refactor. Each test compares its live trace with that record.

Record a new baseline (serially) with::

    SDD_RECORD_TRACES=tests/workflows/golden/sdd-traces.json \
        python -m pytest tests -p no:randomly -n0 -q
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any

GOLDEN_PATH = Path(__file__).resolve().parent / "golden" / "sdd-traces.json"
RECORD_ENV = "SDD_RECORD_TRACES"

_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
_HEX32 = re.compile(r"(?<![0-9a-f])[0-9a-f]{32}(?![0-9a-f])")
_GIT = re.compile(r"(?<![0-9a-f])[0-9a-f]{40}(?![0-9a-f])")
_SHA = re.compile(r"sha256:[0-9a-f]{64}")
_TS = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?")


class Recorder:
    """Collects normalized trace entries for one test."""

    def __init__(self) -> None:
        self.entries: list[list[Any]] = []
        self._runs: dict[str, str] = {}
        self._roots: list[str] = []
        self._seen: set[str] = set()

    def _run(self, state: Any) -> str:
        run_id = str(state.run_id)
        if run_id not in self._runs:
            self._runs[run_id] = f"run{len(self._runs)}"
            root = str(Path(state.project_root).resolve())
            for variant in {root, root.replace("\\", "/"), str(state.project_root)}:
                if variant not in self._roots:
                    self._roots.append(variant)
        return self._runs[run_id]

    def _normalize_text(self, text: str) -> str:
        for root in sorted(self._roots, key=len, reverse=True):
            text = text.replace(root, "<ROOT>")
        for run_id, alias in self._runs.items():
            text = text.replace(run_id, f"<{alias}>")
        text = _UUID.sub("<UUID>", text)
        text = _SHA.sub("<SHA>", text)
        text = _HEX32.sub("<HEX>", text)
        text = _GIT.sub("<GIT>", text)
        return _TS.sub("<TS>", text)

    def _normalize(self, value: Any) -> Any:
        if isinstance(value, str):
            return self._normalize_text(value)
        if isinstance(value, dict):
            return {self._normalize_text(str(k)): self._normalize(v) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [self._normalize(v) for v in value]
        return value

    def digest(self, value: Any) -> str:
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except ValueError:
                pass
        canonical = json.dumps(self._normalize(value), sort_keys=True, ensure_ascii=False, default=str)
        if os.environ.get("SDD_TRACE_DEBUG"):
            with open(os.environ["SDD_TRACE_DEBUG"], "a", encoding="utf-8") as fh:
                fh.write(canonical + "\n")
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:12]

    def observe(self, state: Any, config: dict[str, Any], node: dict[str, Any]) -> None:
        if getattr(state, "workflow_id", None) != "sdd":
            return
        run = self._run(state)
        record = node.get("result") or {}
        kind = config.get("type", "command")
        status = record.get("status")
        output = record.get("output") or {}
        step = str(config.get("id", "?"))
        if kind in {"command", "prompt"} and status == "paused":
            request = output.get("request") or {}
            key = f"req:{request.get('request_id')}"
            if key in self._seen:
                return
            self._seen.add(key)
            args = request.get("args") or ""
            try:
                parsed = json.loads(args) if args else {}
            except ValueError:
                parsed = args
            self.entries.append([
                run, "request", step, request.get("operation"), request.get("mode"), request.get("role"),
                sorted(parsed) if isinstance(parsed, dict) else None, self.digest(parsed),
                self.digest(request.get("authorization")), self.digest(request.get("scope")),
                self.digest(request.get("assignment")), sorted(request.get("input_versions") or {}),
            ])
        elif kind == "gate" and status in {"paused", "completed"}:
            gate_id = output.get("gate_id")
            key = f"gate:{gate_id}:{status}"
            if key in self._seen:
                return
            self._seen.add(key)
            if status == "paused":
                self.entries.append([
                    run, "gate", step, list(output.get("options") or []), self.digest(output.get("binding")),
                ])
            else:
                self.entries.append([
                    run, "choice", step, self._normalize(output.get("choice")),
                    sorted((output.get("persisted") or {}).keys()),
                ])
        elif kind == "validate" and status in {"completed", "failed"}:
            data = output.get("data") if isinstance(output.get("data"), dict) else {}
            self.entries.append([
                run, "validate", step, output.get("check"), output.get("valid"), data.get("outcome"),
                sorted((output.get("persisted") or {}).keys()),
            ])

    def finished(self, state: Any) -> None:
        if getattr(state, "workflow_id", None) != "sdd":
            return
        run = self._run(state)
        status = getattr(state.status, "value", state.status)
        self.entries.append([run, "status", status])


def load_golden() -> dict[str, Any]:
    try:
        return json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def record_path() -> Path | None:
    raw = os.environ.get(RECORD_ENV, "").strip()
    return Path(raw) if raw else None
