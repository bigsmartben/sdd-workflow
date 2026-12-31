"""Run repository governance checks from the checkout root."""

import argparse
from functools import cache
from pathlib import Path
import subprocess
import sys

import yaml

from linter.diagnostics import Finding

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts/python")]

from data_contracts import load_contract_schema, load_domain_rules_catalog, load_strict_json  # noqa: E402
from linter.rules.architecture import boundary, file_helper, naming  # noqa: E402
from linter.rules.ci import actions  # noqa: E402
from linter.rules.prompts import model, structure  # noqa: E402
from linter.rules.sdd import authority, catalog, contracts, workflow  # noqa: E402


def inspect(root: Path, base: str, head: str):
    """Report malformed assets without suppressing independent checks."""
    def check(code, path, fn, *args):
        try:
            for error in fn(*args):
                yield error if isinstance(error, Finding) else Finding(code, path, error)
        except (OSError, ImportError, ValueError, KeyError, TypeError, IndexError, AttributeError,
                RuntimeError, subprocess.CalledProcessError, SyntaxError, yaml.YAMLError) as exc:
            yield Finding(code, path, f"{fn.__name__} could not inspect input ({type(exc).__name__}: {exc})")

    def io_changes():
        for path, line, name in file_helper.check(root, base, head):
            yield Finding("ARCH102", f"{path}:{line}", name)

    def templates():
        yield from contracts.check_templates(root, load_domain_rules_catalog(None))

    def prompt_templates():
        index = load_strict_json(root / model.OUTPUT_INDEX)
        yield from model.check_outputs(root, index)
        yield from model.check_sources(root, index)

    def policy():
        yield from catalog.lint(load_domain_rules_catalog(None), load_contract_schema(None, "contract"))

    @cache
    def roles():
        return load_strict_json(root / "contracts/roles.json")

    def schema():
        yield from contracts.check_schemas(root, load_contract_schema(None, "contract"), roles())

    def routes():
        path = root / "workflows/sdd/workflow.yml"
        yield from workflow.check_entry(root, yaml.safe_load(path.read_text(encoding="utf-8")))
        yield from workflow.check_workflow(workflow.WorkflowDefinition.from_yaml(path), roles())

    yield from check("SDD101", "templates/*.json", templates)
    yield from check("SDD201", "contracts/domain-rules.json", policy)
    yield from check("SDD301", "contracts/*.schema.json", schema)
    yield from check("SDD401", "contracts/roles.json", lambda: contracts.check_ownership(roles()))
    yield from check("SDD501", "workflows/sdd/workflow.yml", routes)
    yield from check("SDD601", "contracts/domain-rules.json",
                     lambda: contracts.check_baseline(root, load_domain_rules_catalog(None), base))
    yield from check("ARCH101", "src", boundary.imports, root)
    yield from check("ARCH102", "src", io_changes)
    yield from check("ARCH103", "pyproject.toml", boundary.package, root)
    yield from check("ARCH104", "src", naming.check, root)
    yield from check("ROLE101", model.REGISTRY, model.check_evidence_sections)
    yield from check("ROLE101", model.REGISTRY, lambda: model.check_roles(roles()))
    yield from check("ROLE201", model.REVIEW, lambda: model.check_tree(root, roles()))
    yield from check("ROLE201", model.OUTPUT_INDEX, prompt_templates)
    yield from check("PROMPT101", "templates/commands", lambda: structure.check(root, roles()))
    yield from check("ROLE401", model.REGISTRY, lambda: authority.check_artifacts(roles()))
    yield from check("ROLE501", model.REGISTRY, lambda: authority.check_permissions(
        roles(), load_strict_json(root / "contracts/human-decision.schema.json")))
    yield from check("CI102", ".github/workflows", actions.check, root)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="HEAD" if (ROOT / ".git").exists() else "")
    parser.add_argument("--head", default="", help="Checked out candidate SHA. Defaults to tracked working tree.")
    args = parser.parse_args()
    if args.base.startswith("-") or args.head.startswith("-"):
        parser.error("invalid Git revision")
    if args.head:
        if not args.base:
            parser.error("supply a Git base")

        def resolve(ref):
            result = subprocess.run(["git", "rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}"],
                                    capture_output=True, cwd=ROOT)
            if result.returncode:
                parser.error(f"unknown revision {ref}")
            return result.stdout

        if resolve(args.head) != resolve("HEAD"):
            parser.error("--head must match this checkout")
    errors = list(inspect(ROOT, args.base, args.head))
    for error in errors:
        print(error, file=sys.stderr)
    if not errors:
        print("SDD repository lint passed")
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
