"""Install, check or remove a project-local Harness connection from sdd-init."""

import argparse
import hashlib
import json
import re
from pathlib import Path

from specify_cli.file_helper import FileHelper, FileHelperError

LOCAL = Path(".sdd/connection")
GUARD = LOCAL / "guard.py"
HOSTS = {
    "codex": (Path(".codex/hooks.json"), ("UserPromptSubmit", "Stop", "Interrupt", "PermissionRequest")),
    "claude": (Path(".claude/settings.local.json"),
               ("UserPromptSubmit", "Stop", "Interrupt", "PermissionRequest", "PermissionDenied", "StopFailure")),
}


def optional(files, path):
    try:
        return files.read_bytes(path)
    except FileNotFoundError:
        return None


def object_from(data):
    def unique(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("Duplicate JSON key")
        return result

    value = json.loads(data if data is not None else b"{}", object_pairs_hook=unique)
    if not isinstance(value, dict):
        raise ValueError("Expected a JSON object")
    return value


def command(root, pin):
    path = (root / GUARD).as_posix()
    # Handler commands pass through the client's shell. Refuse interpolation.
    if not re.fullmatch(r"[\w./: +@~-]+", path) or not re.fullmatch(r"[\w./:+@~-]+", pin):
        raise ValueError("Unsupported shell characters in path or source. Use manual next.")
    return f'uv run --no-project --python ">=3.11" --with "{pin}" python -I -X utf8 "{path}"'


def entry(prefix, host, event):
    return {"hooks": [{"type": "command", "command": f"{prefix} hook {host}",
                       "timeout": 3 if event == "Interrupt" else 12}]}


def configure(files, host, mode, pin, payload):
    if object_from(files.read_bytes(".sdd/core.json")).get("source") != pin:
        raise ValueError("Project source does not match the selected pin")
    path, events = HOSTS[host]
    prefix = command(files.canonical_root, pin)
    record = LOCAL / f"{host}.json"
    previous = object_from(optional(files, record))
    raw = optional(files, path)
    config = object_from(raw)
    hooks = config.setdefault("hooks", {})
    if not isinstance(hooks, dict):
        raise ValueError("Invalid hooks object")
    before = json.dumps(config)
    for event in events:
        group = hooks.get(event, [])
        if not isinstance(group, list):
            raise ValueError(f"Invalid {event} configuration")
        old = entry(previous.get("prefix"), host, event) if previous else None
        desired = entry(prefix, host, event)
        kept = []
        found = False
        for item in group:
            if not isinstance(item, dict):
                raise ValueError(f"Invalid {event} group")
            if item == old or item == desired:
                if mode != "remove" and not found:
                    kept.append(desired)
                found = True
                continue
            if "guard.py" in json.dumps(item) and f"hook {host}" in json.dumps(item):
                raise ValueError(f"Modified SDD handler for {event}. Review manually.")
            kept.append(item)
        if mode != "remove" and not found:
            kept.append(desired)
        if kept:
            hooks[event] = kept
        elif event in hooks:
            del hooks[event]

    current = optional(files, GUARD)
    digest = hashlib.sha256(payload).hexdigest()
    known = object_from(optional(files, LOCAL / "guard.json"))
    if (mode != "remove" and current is not None and current != payload
            and hashlib.sha256(current).hexdigest() != known.get("sha256")):
        raise ValueError("Preserved edited guard.py. Review manually.")
    updated = json.dumps(config) != before
    if mode == "check":
        if updated or current != payload or previous.get("prefix") != prefix:
            raise ValueError("Connection missing or stale")
    else:
        if mode == "install":
            files.mkdir(LOCAL, parents=True, exist_ok=True)
            if current != payload:
                files.write_bytes(GUARD, payload)
            files.write_text(LOCAL / "guard.json", json.dumps({"sha256": digest}))
            files.write_text(record, json.dumps({"prefix": prefix}))
        if updated:
            files.mkdir(path.parent, parents=True, exist_ok=True)
            files.write_text(path, json.dumps(config, indent=2, ensure_ascii=False) + "\n", mode=0o600)
        if mode == "remove" and previous:
            files.delete(record)
    return {"config": str(path), "mode": mode, "command": prefix, "config_changed": updated}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("host", choices=HOSTS)
    parser.add_argument("mode", choices=["install", "check", "remove"])
    parser.add_argument("pin")
    args = parser.parse_args()
    try:
        with FileHelper(Path(__file__).parent) as source, FileHelper(Path.cwd()) as project:
            print(json.dumps(configure(project, args.host, args.mode, args.pin,
                                       source.read_bytes("guard.py"))))
    except (ValueError, OSError, FileHelperError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
