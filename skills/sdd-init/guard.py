"""Project-local Harness connection. Only workflow next may run from a hook."""

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

from specify_cli.file_helper import FileHelper, FileHelperError

LOCAL = Path(".sdd/connection")
IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}")
TOKEN = re.compile(r"[0-9a-f]{64}")


def session_key(host, root, session):
    return hashlib.sha256(json.dumps([host, str(root), session]).encode()).hexdigest()


def inspect(root, run):
    """Use the same pinned interpreter as this connection, with no shell."""
    result = subprocess.run(
        [sys.executable, "-I", "-X", "utf8", "-c", "from specify_cli import main; main()",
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


def stop(state, root, event):
    if state.get("active") is not True:
        return {}
    run = state.get("run")
    if not isinstance(run, str) or not IDENTIFIER.fullmatch(run):
        return pause(state)
    if (event.get("permission_mode") == "plan" or event.get("background_tasks")
            or event.get("reason") in ("interrupt", "cancel", "permission_denied")
            or "SDD_PAUSED" in (event.get("last_assistant_message") or "")):
        return pause(state)
    action = inspect(root, run)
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
        return {"systemMessage": f"SDD paused without progress. Check workflow next {run} --json."}
    state["reminded"] = rid
    return {
        "decision": "block",
        "reason": (
            f"SDD run {run} still has request {rid}. Read workflow next {run} --json "
            "using the project pin. Check existing evidence before doing any more work. "
            "Never repeat completed work or infer success. Report only verified results, "
            "then follow next immediately. If blocked, interrupted, awaiting clarification "
            "or permission, pause the binding, report SDD_PAUSED with the reason and "
            "recovery command, and stop. Never decide a gate."
        ),
    }


def handle(files, host, event):
    session = event.get("session_id")
    if (not isinstance(session, str) or not session.strip() or event.get("agent_id")
            or not event.get("cwd") or Path(event["cwd"]).resolve() != files.root):
        return {}
    token = session_key(host, files.root, session)
    kind = event.get("hook_event_name")
    try:
        files.stat(LOCAL / "sessions" / f"{token}.json")
        bound = True
    except FileNotFoundError:
        bound = False
    if kind == "UserPromptSubmit":
        # A fresh human turn must never inherit automatic continuation.
        if bound:
            change(files, token, pause)
        if re.search(r"\bsdd-wf-[a-z0-9-]+\b|\bworkflow run\b|\bspeckit workflow\b",
                     event.get("prompt", ""), re.IGNORECASE):
            return {"hookSpecificOutput": {
                "hookEventName": kind,
                "additionalContext": f"SDD session key for explicit workflow binding only: {token}",
            }}
        return {}
    if not bound:
        return {}
    if kind in ("Interrupt", "PermissionRequest", "PermissionDenied", "StopFailure"):
        return change(files, token, pause)
    if kind == "Stop":
        return change(files, token, lambda state: stop(state, files.root, event))
    return {}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["hook", "bind", "pause"])
    parser.add_argument("key")
    parser.add_argument("run", nargs="?")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    try:
        with FileHelper(root) as files:
            if args.mode == "hook":
                reply = handle(files, args.key, json.load(sys.stdin.buffer))
            elif args.mode == "bind":
                reply = bind(files, args.key, args.run or "")
            else:
                reply = change(files, args.key, pause)
    except (ValueError, TypeError, AttributeError, FileHelperError, OSError, subprocess.SubprocessError) as exc:
        if args.mode != "hook":
            parser.error(str(exc))
        reply = {"systemMessage": "SDD guard unavailable. Recover manually with workflow next."}
    print(json.dumps(reply))


if __name__ == "__main__":
    main()
