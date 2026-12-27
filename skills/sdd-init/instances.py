"""Bind the installed logical Roles to confirmed, project-local Harness models."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from sdd_workflow.core.roles import REQUIRED_ROLES, parse_role_registry
from sdd_workflow.file_helper import FileHelper

TARGETS = {
    "codex": (".codex/agents", ".toml"),
    "agy": (".agents/agents", ".md"),
    "copilot": (".github/agents", ".agent.md"),
}
TIERS = ("flagship", "standard", "fast")
EFFORTS = ("minimal", "low", "medium", "high", "xhigh", "max")
STATE = Path(".sdd/connection")


def discover(client: str, descriptions: dict[str, str]) -> dict[str, list[str]]:
    if client == "codex":
        home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
        with FileHelper(home) as files:
            models = json.loads(files.read_text("models_cache.json"))["models"]
        for model in models:
            if model.get("visibility") == "list":
                descriptions[model["slug"]] = model.get("description", "")
        return {
            model["slug"]: [item["effort"] for item in model["supported_reasoning_levels"]]
            for model in models if model.get("visibility") == "list"
        }
    if client == "agy":
        result = subprocess.run(
            ["agy", "models"], capture_output=True, encoding="utf-8", timeout=60, check=True
        )
        models = {}
        for line in result.stdout.splitlines():
            parts = line.split(maxsplit=1)
            if not parts:
                continue
            token = parts[0]
            family, _, effort = token.rpartition("-")
            if family and effort in EFFORTS:
                models.setdefault(family, []).append(effort)
                if len(parts) == 2:
                    descriptions[token] = parts[1]
        return models
    raise ValueError("Supply --inventory from the active Copilot /model picker")


def validate_inventory(models: dict) -> None:
    if not isinstance(models, dict) or not models:
        raise ValueError("Expected a non-empty inventory of model IDs and supported efforts")
    for model, efforts in models.items():
        if (not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._:/+-]*", model)
                or model.lower() in ("auto", "inherit")
                or not isinstance(efforts, list) or not efforts
                or not all(isinstance(value, str) for value in efforts)):
            raise ValueError(f"Invalid model or efforts for {model!r}")


def assignments(values, allowed):
    result = {}
    for value in values:
        key, sep, selected = value.partition("=")
        if not sep or key not in allowed or key in result or not selected:
            raise ValueError(f"Invalid or duplicate selection: {value}")
        result[key] = selected
    return result


def resolve(roles, models, tiers, exceptions):
    validate_inventory(models)
    for tier, model in tiers.items():
        if tier not in TIERS or model not in models:
            raise ValueError(f"Unavailable mapping {tier}={model}")
    bindings = {}
    errors = []
    for name, role in roles.items():
        model = tiers.get(role.model_tier)
        effort = exceptions.get(name, role.reasoning_effort)
        if not model or effort not in EFFORTS or effort not in models[model]:
            errors.append(f"{name} needs {role.model_tier}/{effort}, available {models.get(model, [])}")
            continue
        bindings[name] = {"model": model, "effort": effort}
    if errors:
        raise ValueError(" | ".join(errors))
    return bindings


def render(client, role, model, effort):
    name = role.role_id
    instructions = (
        f"Follow AGENTS.md and .sdd/roles/{name}.md for the assigned Command and mode. "
        "Respect request scope, authorization and isolation. Return factual outcomes and evidence "
        "to the caller without advancing the workflow."
    )
    fields = {"name": name, "description": role.summary, "model": model}
    if client == "codex":
        fields.update(model_reasoning_effort=effort, developer_instructions=instructions)
        return "".join(f"{key} = {json.dumps(value, ensure_ascii=False)}\n"
                       for key, value in fields.items())
    if client == "agy":
        # Native frontmatter accepts coarse tiers only. Bind the concrete model at launch.
        fields["model"] = "inherit"
    else:
        fields["reasoning-effort"] = effort
    header = "".join(f"{key}: {json.dumps(value, ensure_ascii=False)}\n"
                     for key, value in fields.items())
    return f"---\n{header}---\n\n{instructions}\n"


def read(files, path):
    try:
        return files.read_bytes(path)
    except FileNotFoundError:
        return None


def build(files, client, tiers, exceptions, models):
    registry = parse_role_registry(files.read_text(".sdd/contracts/roles.json"))
    roles = registry.roles
    bindings = resolve(roles, models, tiers, exceptions)
    outputs = {}
    for name, binding in bindings.items():
        role = roles[name]
        files.stat(f".sdd/roles/{name}.md")
        outputs[name] = render(client, role, **binding).encode()
        binding["tier"] = role.model_tier
        binding["requested_effort"] = role.reasoning_effort
        binding["sha256"] = hashlib.sha256(outputs[name]).hexdigest()
        if client == "agy":
            binding["model_id"] = f"{binding['model']}-{binding['effort']}"
    record = {"client": client, "tiers": tiers, "exceptions": exceptions, "roles": bindings}
    return outputs, record


def replace(files, path, old, new):
    if read(files, path) != old:
        raise ValueError(f"Concurrent change: {path}")
    if new is None:
        files.delete(path, directory=False)
    elif old is None:
        # A failed write can leave a partial file. Publish only a complete
        # file and preserve any destination created during staging.
        with files.temporary_directory(path.parent) as staging:
            staged = staging / path.name
            files.create_bytes(staged, new)
            files.move_noreplace(staged, path)
    else:
        files.write_bytes(path, new)


def update(files, client, action, models, tiers, exceptions):
    directory, suffix = TARGETS[client]
    manifest = STATE / f"{client}.instances.json"
    previous = read(files, manifest)
    saved = json.loads(previous) if previous is not None else None
    if previous is not None and (
        not isinstance(saved, dict) or saved.get("client") != client
        or set(saved.get("roles", {})) != set(REQUIRED_ROLES)
    ):
        raise ValueError(f"Invalid instance record: {manifest}")
    if client == "copilot" and action != "remove":
        for name in REQUIRED_ROLES:
            legacy = Path(directory) / (name + ".md")
            if read(files, legacy) is not None:
                raise ValueError(f"Duplicate native agent: {legacy}")
    if action in ("check", "remove") and not saved:
        raise ValueError(f"No confirmed instances for {client}")
    if action == "check":
        tiers, exceptions = saved["tiers"], saved["exceptions"]
        if not isinstance(tiers, dict) or not isinstance(exceptions, dict):
            raise ValueError(f"Invalid selections in {manifest}")
        if set(exceptions).difference(REQUIRED_ROLES):
            raise ValueError(f"Unknown Role exception in {manifest}")
    outputs, record = {}, None
    if action != "remove":
        outputs, record = build(files, client, tiers, exceptions, models)
    changes = []
    for name in REQUIRED_ROLES:
        path = Path(directory) / (name + suffix)
        old = read(files, path)
        if old is not None and (
            not saved or hashlib.sha256(old).hexdigest() != saved["roles"][name]["sha256"]
        ):
            raise ValueError(f"Unmanaged or modified instance: {path}")
        if old != outputs.get(name):
            changes.append((path, old, outputs.get(name)))
    if record != saved:
        data = (json.dumps(record, indent=2) + "\n").encode() if record else None
        changes.append((manifest, previous, data))
    if action == "check" and changes:
        raise ValueError("Missing or outdated instances: " + ", ".join(str(c[0]) for c in changes))
    if action in ("apply", "remove"):
        if outputs:
            files.mkdir(directory, parents=True, exist_ok=True)
        completed = []
        try:
            for path, old, new in changes:
                replace(files, path, old, new)
                completed.append((path, new, old))
        except Exception:
            for change in reversed(completed):
                replace(files, *change)
            raise
    return {"instances": record, "changed": [path.as_posix() for path, _, _ in changes]}


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("action", choices=("discover", "plan", "apply", "check", "remove"))
    parser.add_argument("--client", required=True, choices=TARGETS)
    parser.add_argument("--inventory", help="JSON model-to-efforts object or - for stdin")
    parser.add_argument("--tier", action="append", default=[], metavar="TIER=MODEL")
    parser.add_argument("--effort", action="append", default=[], metavar="ROLE=LEVEL")
    args = parser.parse_args()
    try:
        tiers = assignments(args.tier, TIERS)
        exceptions = assignments(args.effort, REQUIRED_ROLES)
        if args.action not in ("plan", "apply") and (tiers or exceptions):
            raise ValueError("Selections are only valid for plan or apply")
        models = {}
        descriptions = {}
        if args.action != "remove":
            if args.inventory is None:
                models = discover(args.client, descriptions)
            else:
                models = json.load(sys.stdin) if args.inventory == "-" else json.loads(args.inventory)
            validate_inventory(models)
        with FileHelper(Path.cwd()) as files:
            if args.action == "discover":
                roles = parse_role_registry(files.read_text(".sdd/contracts/roles.json")).roles
                requirements = {name: [r.model_tier, r.reasoning_effort] for name, r in roles.items()}
                current = read(files, STATE / f"{args.client}.instances.json")
                return {"models": models, "descriptions": descriptions, "requirements": requirements,
                        "current": json.loads(current) if current is not None else None}
            if args.action in ("plan", "check"):
                return update(files, args.client, args.action, models, tiers, exceptions)
            files.stat(".sdd/contracts/roles.json")
            files.mkdir(STATE, parents=True, exist_ok=True)
            with files.exclusive_lock(STATE / f"{args.client}.instances.lock"):
                return update(files, args.client, args.action, models, tiers, exceptions)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"Instance error: {exc}\n")


if __name__ == "__main__":
    print(json.dumps(main(), indent=2))
