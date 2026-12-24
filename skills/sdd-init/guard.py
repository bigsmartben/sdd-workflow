"""Client-neutral binding and bounded continuation advice. No event handling."""

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

from sdd_workflow.file_helper import FileHelper, FileHelperError

LOCAL = Path(".sdd/connection")
IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}")
TOKEN = re.compile(r"[0-9a-f]{64}")


def session_key(host, root, session):
    return hashlib.sha256(json.dumps([host, str(root), session]).encode()).hexdigest()


def inspect(root, run):
    """Use the same pinned interpreter as this connection, with no shell."""
    result = subprocess.run(
        [sys.executable, "-I", "-X", "utf8", "-c", "from sdd_workflow import main; main()",
         "workflow", "next", run, "--json"],
        cwd=root, stdin=subprocess.DEVNULL, capture_output=True, timeout=8, check=True,
    )
    return json.loads(result.stdout)


def change(files, token, operation):
    if not TOKEN.fullmatch(token):
        raise ValueError("Invalid session key")
    directory = LOCAL / "sessions"
    files.mkdir(directory, parents=True, exist_ok=True)
    path = directory / f"{token}.json"
    with files.exclusive_lock(path.with_suffix(".lock")):
        try:
            state = json.loads(files.read_text(path))
        except FileNotFoundError:
            state = {}
        if not isinstance(state, dict):
            raise ValueError("Invalid binding")
        before = state.copy()
        reply = operation(state)
        if state != before:
            files.write_text(path, json.dumps(state), mode=0o600)
        return reply


def bind(files, token, run):
    if not IDENTIFIER.fullmatch(run):
        raise ValueError("Invalid run ID")

    def attach(state):
        if not state.get("active") or state.get("run") != run:
            state.clear()
            state.update(run=run, active=True)
        return {"run_id": run, "active": True}

    return change(files, token, attach)


def pause(state):
    state.clear()
    return {}


def advise(state, root):
    if state.get("active") is not True:
        return {}
    run = state.get("run")
    if not isinstance(run, str) or not IDENTIFIER.fullmatch(run):
        return pause(state)
    try:
        action = inspect(root, run)
        if not isinstance(action, dict):
            raise ValueError("Invalid next response")
    except (ValueError, OSError, subprocess.SubprocessError):
        pause(state)
        return {"action": "pause", "reason": f"Inspection failed. Check workflow next {run} --json."}
    if (action.get("type") != "request" or action.get("status") != "paused"
            or action.get("run_id") != run):
        return pause(state)
    request = action.get("request")
    if not isinstance(request, dict) or request.get("run_id") != run:
        return pause(state)
    rid = request.get("request_id")
    if (not isinstance(rid, str) or not IDENTIFIER.fullmatch(rid)
            or request.get("kind") not in ("command", "prompt")):
        return pause(state)
    if state.get("reminded") == rid:
        pause(state)
        return {"action": "pause", "reason": f"No progress. Check workflow next {run} --json."}
    state["reminded"] = rid
    return {
        "action": "remind",
        "reason": (
            f"SDD run {run} still has request {rid}. Read workflow next {run} --json "
            "using the project pin. Check existing evidence before doing any more work. "
            "Never repeat completed work or infer success. Report only verified results, "
            "then follow next immediately. If blocked, interrupted, awaiting clarification "
            "or permission, pause the binding, report SDD_PAUSED with the reason and "
            "recovery command, and stop. Never decide a gate."
        ),
    }


def handle(files, action, token, run=None):
    if not TOKEN.fullmatch(token):
        raise ValueError("Invalid session key")
    if action == "bind":
        return bind(files, token, run or "")
    try:
        files.stat(LOCAL / "sessions" / f"{token}.json")
    except FileNotFoundError:
        return {}
    if action == "release":
        return change(files, token, pause)
    if action == "check":
        return change(files, token, lambda state: advise(state, files.root))
    raise ValueError("Unknown binding operation")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["key", "bind", "release", "check"])
    parser.add_argument("identity", help="Native session ID for key, opaque key otherwise")
    parser.add_argument("run", nargs="?")
    parser.add_argument("--client", required=True)
    parser.add_argument("--version")
    parser.add_argument("--config", action="append")
    parser.add_argument("--lab", type=Path)
    parser.add_argument("--probe", action="store_true", help="Only for isolated acceptance probes")
    args = parser.parse_args()
    try:
        with FileHelper(Path.cwd()) as files:
            if not args.identity.strip() or not args.client.strip():
                raise ValueError("Missing client or session identity")
            if args.mode == "key":
                reply = {"key": session_key(args.client, files.canonical_root, args.identity)}
            elif args.mode == "release":
                reply = handle(files, "release", args.identity)
            else:
                # Target Agent maps native events. Recheck evidence before each
                # production action, including after version or config changes.
                if args.probe:
                    if not args.lab or args.lab.resolve() != files.canonical_root:
                        raise ValueError("Probe must run in its designated scratch project")
                else:
                    if not args.lab or not args.version or not args.config:
                        raise ValueError("Missing verification context")
                    sys.path.insert(0, str(Path(__file__).resolve().parent))
                    from verify import report_for

                    report = report_for(files, args.lab, args.client, args.version, args.config)
                    if not report["automatic"]:
                        handle(files, "release", args.identity)
                        raise ValueError("Unverified continuation. Use workflow next manually.")
                reply = handle(files, args.mode, args.identity, args.run)
    except (ValueError, TypeError, AttributeError, FileHelperError, OSError, subprocess.SubprocessError) as exc:
        reply = {"action": "pause", "reason": f"{exc}. Recover with workflow next."}
    print(json.dumps(reply))


if __name__ == "__main__":
    main()
