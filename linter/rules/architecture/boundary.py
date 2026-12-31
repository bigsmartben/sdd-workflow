"""Core must not reference removed distribution or dispatch packages."""

import ast
import re
from importlib.util import resolve_name
from pathlib import Path
import tomllib

from linter.diagnostics import Finding

REMOVED = {
    "_agent_config", "_download_security", "_init_options", "_installed_list_json",
    "agents", "artifacts", "authentication", "bundles", "catalogs", "command_init",
    "events", "extensions", "integrations", "integration_runtime", "integration_state",
    "mcp_server", "presets", "selfs", "shared_infra", "workflows.catalog",
    "workflows.function", "workflows.overlay", "workflows.step.catalog",
    "workflows.step.github", "workflows.step.init", "workflows.step.shell", "workflows.step.slot",
}


def import_targets(node, package):
    if isinstance(node, ast.Import):
        yield from (alias.name for alias in node.names)
    elif isinstance(node, ast.ImportFrom):
        module = "." * node.level + (node.module or "")
        module = resolve_name(module, package) if node.level else module
        yield module
        yield from (f"{module}.{alias.name}" for alias in node.names)


def calls_linter(node):
    """Recognize explicit importlib and Python module calls with literal targets."""
    if not isinstance(node, ast.Call) or not node.args:
        return False
    name = node.func.id if isinstance(node.func, ast.Name) else getattr(node.func, "attr", "")
    target = node.args[0]
    if name in {"import_module", "__import__", "run_module"} and isinstance(target, ast.Constant):
        return str(target.value).split(".")[0] == "linter"
    if name in {"run", "Popen", "check_call", "check_output", "call"} and isinstance(target, (ast.Tuple, ast.List)):
        literals = [arg.value if isinstance(arg, ast.Constant) else None for arg in target.elts]
        return any(flag == "-m" and str(module).split(".")[0] == "linter"
                   for flag, module in zip(literals, literals[1:]))
    return False


def imports(root):
    for directory, base in (("src/sdd_workflow", "sdd_workflow"), ("scripts/python", "scripts.python"),
                            ("skills/sdd-init", "skills.sdd_init")):
        source = root / directory
        for path in sorted(source.rglob("*.py")):
            package = ".".join((base, *path.relative_to(source).parent.parts))
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"), filename=str(path))):
                if calls_linter(node):
                    yield Finding("ARCH101", f"{path.relative_to(root).as_posix()}:{node.lineno}",
                                  "product cannot invoke repository lint")
                for target in import_targets(node, package):
                    target = target.removeprefix("sdd_workflow.")
                    if target.split(".")[0] == "linter" or (base == "sdd_workflow" and any(
                        target == name or target.startswith(f"{name}.") for name in REMOVED
                    )):
                        yield Finding("ARCH101", f"{path.relative_to(root).as_posix()}:{node.lineno}",
                                      f"prohibited import {target}")
                        break


ARTIFACT_TEMPLATES = (
    "acceptance-template.json",
    "agents-template.md",
    "analyze-architecture-template.md",
    "analyze-implementation-template.md",
    "analyze-requirements-template.md",
    "analyze-tasks-template.md",
    "analyze-template.md",
    "audit-template.md",
    "automate-template.md",
    "bug-template.json",
    "cleanup-template.md",
    "command-templates.json",
    "decision-template.md",
    "demo-template.md",
    "experiment-template.md",
    "explore-template.json",
    "governance-template.json",
    "implement-rules-template.md",
    "implement-template.md",
    "prototype-template.md",
    "refactor-template.json",
    "research-template.json",
    "retirement-template.json",
    "spec-template.json",
    "tasks-template.json",
    "test-design-template.md",
    "uat-template.json",
    "verify-template.json",
)


def package(root: Path):
    config = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    wheel = config["tool"]["hatch"]["build"]["targets"]["wheel"]
    if any(re.match(r"^\s*linter(?![-.\w])", dep, re.I) for dep in config["project"]["dependencies"]):
        yield "project.dependencies cannot include linter"
    if wheel["packages"] != ["src/sdd_workflow"] or config["project"]["scripts"] != {"sdd": "sdd_workflow:main"}:
        yield "wheel.packages or project.scripts exposes a non-Core package or command"
    expected = {
        "templates/commands": "commands",
        "scripts/python": "scripts/python",
        "skills/sdd-init": "skills/sdd-init",
        "contracts": "contracts",
        "workflows/entry.md": "workflows/entry.md",
        "workflows/sdd": "workflows/sdd",
        **{f"templates/{name}": f"templates/{name}" for name in ARTIFACT_TEMPLATES},
    }
    mappings = wheel["force-include"]
    for name in sorted(set(mappings) | set(expected)):
        if name not in expected or mappings.get(name) != f"sdd_workflow/core_pack/{expected[name]}":
            yield f"wheel.force-include[{name}] unexpected or missing Core mapping"
        elif not (root / name).exists():
            yield f"missing packaged asset {name}"
    allowed = {
        f"python/{name}.py" for name in (
            "common", "check_prerequisites", "cleanup_check", "contract_check", "create_new_feature",
            "data_contracts", "research_evidence", "resolve_template", "sdd_evidence", "sdd_impact",
            "sdd_conditions", "sdd_reports", "setup_tasks"
        )
    }
    scripts = root / "scripts"
    actual = {p.relative_to(scripts).as_posix() for p in scripts.glob("*/*") if p.is_file()}
    actual.update(p.relative_to(scripts).as_posix() for p in (scripts / "python").rglob("*")
                  if p.is_file() and "__pycache__" not in p.parts)
    for script in sorted(actual ^ allowed):
        yield f"scripts/{script} is {'missing' if script in allowed else 'not a reviewed Python project script'}"
