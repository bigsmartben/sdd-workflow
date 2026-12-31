"""FileHelper-backed CLI boundary for test collection and per-case reuse."""

from __future__ import annotations

import json
import re
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path

from .._file_policy import project_files
from ..workflows.step.validate import _load_contract_check
from .data_contracts import _load_data_contracts


def _execute(root, files, spec, argv):
    command = json.loads(argv)
    if not isinstance(command, list) or not command or not all(isinstance(s, str) and s for s in command):
        raise ValueError("--argv requires an explicit JSON argument array.")
    report = Path(_load_data_contracts().validate_rel_path(spec["report_path"]))
    capture = spec.get("capture", "file")
    if capture not in ("file", "stdout", "stderr"):
        raise ValueError("capture must be file, stdout or stderr.")
    try:
        files.stat(report)
    except FileNotFoundError:
        pass
    else:
        raise ValueError("Use a new path for each execution report.")
    started = datetime.now(UTC).isoformat()
    start = time.monotonic()
    # Only direct CLI arguments may request execution. Never run a stored entrypoint.
    run = subprocess.run(command, cwd=root, capture_output=True, check=False)
    elapsed = time.monotonic() - start
    if capture != "file":
        files.mkdir(report.parent, parents=True, exist_ok=True)
        files.create_bytes(report, run.stdout if capture == "stdout" else run.stderr)
    dc = _load_data_contracts()
    return {"exit_code": run.returncode, "duration_seconds": elapsed}, {
        "mode": "direct", "inputs": "observed", "started_at": started,
        "argv_digest": dc.sha256_bytes(dc.canonical_json_bytes(command)),
    }


def process(root: Path, operation: str, spec_path: str, output: str | None, argv: str | None = None) -> dict:
    dc = _load_data_contracts()
    cc = _load_contract_check()
    tools = cc.evidence_tools()
    with project_files(root) as files:
        croot = files.canonical_root
        spec = dc.load_strict_json_bytes(files.read_bytes(dc.validate_rel_path(spec_path)))
        if not isinstance(spec, dict):
            raise TypeError("Expected a JSON object.")
        project = tools.ProjectInputs(croot)
        if operation == "impact":
            if "evidence_records" in spec:
                return {"valid": True, **cc.assess_evidence(project, spec)}
            if "changed_paths" not in spec:
                raise ValueError("Expected changed_paths or evidence_records in spec.")
            return {"valid": True, **project.impact(spec["changed_paths"])}
        if output:
            dest = dc.validate_rel_path(output)
            match = re.fullmatch(r"evidence/(?:implement|qa|architect)/(EVD-[0-9]{3,})\.json", dest)
            if not match:
                raise ValueError("Expected evidence/{implement,qa,architect}/EVD-###.json.")
            eid = match[1]
            try:
                files.stat(dest)
            except FileNotFoundError:
                pass
            else:
                raise ValueError(f"Evidence already exists: {dest}")
        if operation == "collect":
            if not output:
                raise ValueError("Collection requires --output.")
            metrics = {}
            execution = None
            if argv is not None:
                before = tools.preflight(cc, project, spec)
                workspace = project.workspace()
                metrics, execution = _execute(croot, files, spec, argv)
                execution["workspace"] = workspace
                project = tools.ProjectInputs(croot)
            record = tools.collect(cc, project, spec, eid, metrics, execution)
            if argv is not None:
                after = (
                    [
                        {k: v for k, v in row.items() if k != "status"}
                        for row in record["verification"]["case_results"]
                    ],
                    record["version_binding"]["contract_ref"],
                    record["method"]["command_or_steps"],
                    record["verification"].get("acceptance"),
                )
                if before != after:
                    raise ValueError("Verification inputs changed during execution.")
            result = {"valid": True, "metrics": record["actual_result"]["metrics"]}
        elif operation == "verify":
            result = {"valid": True, **cc.assess_evidence(project, spec)}
            if not output:
                return result
            record = tools.project_record(croot, spec, result, eid)
        else:
            raise ValueError("Unknown evidence operation.")
        bound = record["verification"].get("execution", {}).get("inputs") != "unknown"
        check = cc.check_evidence(croot, record, verify_files=True, verify_source_digests=bound)
        if not check["valid"]:
            return check
        result.update(evidence_records=[dest], test_reports=tools.native_reports(record))
        parent = Path(dest).parent
        files.mkdir(parent, parents=True, exist_ok=True)
        with files.temporary_directory(parent) as stage:
            temp = stage / Path(dest).name
            files.create_bytes(temp, dc.canonical_json_bytes(record))
            files.move_noreplace(temp, dest)
        return {**result, "evidence_id": eid, "path": dest, "execution_status": record["execution_status"]}
