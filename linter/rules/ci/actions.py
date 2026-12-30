"""Inspect Actions YAML, including inline mappings and reusable job references."""

import re

import yaml

from linter.diagnostics import Finding


PINNED_SHA_RE = re.compile(r"@[0-9a-f]{40}$", re.IGNORECASE)
WORKFLOW_LIVE_AUDIT_REQUIREMENTS = '"${{ runner.temp }}/sdd-audit-requirements.txt"'
COMMITTED_AUDIT_REQUIREMENTS = ".github/security-audit-requirements.txt"
WORKFLOW_COMPILE_SCHEDULED_TEST_EXTRA_DEPS = (
    "uv pip compile pyproject.toml --extra test "
    '--python-version "${{ matrix.python-version }}" --upgrade --generate-hashes --quiet '
    f"--output-file {WORKFLOW_LIVE_AUDIT_REQUIREMENTS}"
)
LOCAL_REFRESH_TEST_EXTRA_DEPS = (
    "uv pip compile pyproject.toml --extra test --universal --upgrade --generate-hashes "
    f"--quiet --no-header --output-file {COMMITTED_AUDIT_REQUIREMENTS}"
)
WORKFLOW_SYNC_SCRIPT = "python .github/scripts/check_security_requirements.py"
WORKFLOW_LIVE_PIP_AUDIT = (
    "uvx --from pip-audit==2.10.0 pip-audit --disable-pip --require-hashes "
    f"-r {WORKFLOW_LIVE_AUDIT_REQUIREMENTS} --progress-spinner off"
)
LOCAL_PIP_AUDIT = (
    "uvx --from pip-audit==2.10.0 pip-audit --disable-pip --require-hashes "
    f"-r {COMMITTED_AUDIT_REQUIREMENTS} --progress-spinner off"
)


CHECK_STEPS = (
    "Lint repository",
    "Check committed audit requirements are current",
    "Run pip-audit (committed requirements)",
    "Run ruff check",
    "Run git diff --check",
    "Verify the documentation globs match files",
    "Run markdownlint-cli2",
    "Run shellcheck on shell scripts",
)
PYTHON_CHECK_STEPS = (
    "Lint repository",
    "Run ruff check",
    "Check committed audit requirements are current",
    "Run pip-audit (committed requirements)",
)

BASE = "${{ github.event.pull_request.base.sha || 'HEAD^1' }}"
HEAD = "${{ github.sha }}"
PYTHONS = ["3.11", "3.12", "3.13", "3.14", "3.15"]


def lint_job(root, doc):
    triggers = doc.get("on", doc.get(True))
    if triggers != {"pull_request": {"branches": ["main"]}, "workflow_dispatch": None,
                    "schedule": [{"cron": "17 4 * * 1"}]}:
        yield "on must cover pull_request to main, dispatch and weekly audits"
    jobs = doc["jobs"]
    job = jobs["checks"]
    if (set(jobs) != {"checks", "dependency-audit-scheduled"} or job.get("strategy")
            or job.get("if") != "${{ github.event_name != 'schedule' }}"
            or job["name"] != "Lint & dependency audit" or job["runs-on"] != "ubuntu-latest"):
        yield "jobs.checks must run the shared PR and dispatch checks"
    steps = job["steps"]
    by_name = {step["name"]: step for step in steps}
    if len(steps) != len(by_name) or job.get("continue-on-error", False) is not False or any(
            s.get("continue-on-error", False) is not False for s in steps):
        yield "jobs.checks requires unique steps and failure propagation"
    for action, name, key in (("actions/checkout@", "Checkout", "checkout"),
                              ("actions/setup-python@", "Set up Python", "python"),
                              ("astral-sh/setup-uv@", "Install uv", "uv")):
        if [s.get("id") for s in steps if s.get("uses", "").startswith(action)] != [key] or by_name[name]["id"] != key:
            yield f"jobs.checks.steps requires one {action} action with id {key}"
    if by_name["Checkout"]["with"] != {"fetch-depth": 0} or "if" in by_name["Checkout"]:
        yield "Checkout must fetch the default merge commit and full history"
    if by_name["Set up Python"]["with"]["python-version"] != "3.14":
        yield "Set up Python must select 3.14"
    for name in (*CHECK_STEPS, "Set up Python", "Install uv"):
        prereqs = ["checkout"]
        if name in PYTHON_CHECK_STEPS:
            prereqs += ["uv", "python"]
        if name == "Run markdownlint-cli2":
            prereqs += ["documentation-globs"]
        condition = "${{ !cancelled()" + "".join(f" && steps.{k}.outcome == 'success'" for k in prereqs) + " }}"
        if by_name[name].get("if") != condition:
            yield f"jobs.checks.steps[{name}].if must depend only on {prereqs} and cancellation"
    lint = by_name["Lint repository"]
    if lint.get("env") != {"LINT_BASE": BASE, "LINT_HEAD": HEAD} or lint["run"].splitlines() != [
        "uv sync --no-install-project",
        'uv run --no-sync python -m linter --base "$LINT_BASE" --head "$LINT_HEAD"',
    ]:
        yield "Lint repository.run must invoke python -m linter with the event base and checked-out head"
    sync = by_name["Check committed audit requirements are current"]
    audit = by_name["Run pip-audit (committed requirements)"]
    markdown = by_name["Run markdownlint-cli2"]
    if (sync["env"].get("DEPENDENCY_DIFF_BASE") != BASE or sync["env"].get("DEPENDENCY_DIFF_HEAD") != HEAD
            or sync["run"] != WORKFLOW_SYNC_SCRIPT or audit["run"] != LOCAL_PIP_AUDIT
            or not steps.index(sync) < steps.index(audit) < steps.index(markdown)):
        yield "audit the hashed snapshot and check synchronization before running Markdown configuration"
    if by_name["Run ruff check"]["run"] != "uvx ruff@0.15.0 check src tests scripts/ci.py linter":
        yield "Run ruff check.run must lint the sources, tests and linter"
    if (by_name["Run git diff --check"]["run"] != "git diff-tree --check --no-commit-id --root --diff-merges=first-parent -r HEAD"
            or by_name["Run shellcheck on shell scripts"]["run"] != "git ls-files -z -- '*.sh' | xargs -0 --no-run-if-empty shellcheck --severity=error"):
        yield "preserve whitespace and shell checks"
    doc_globs = job["env"]["DOC_GLOBS"].split()
    if (not doc_globs or [s for s in steps if "markdownlint-cli2-action" in s.get("uses", "")] != [markdown]
            or markdown["with"].get("globs") != "${{ env.DOC_GLOBS }}"
            or by_name["Verify the documentation globs match files"].get("id") != "documentation-globs"):
        yield Finding("CI104", ".github/workflows/lint.yml", "markdownlint must use verified DOC_GLOBS")
    for glob in doc_globs:
        if glob[0] in "'\"" or glob[-1] in "'\"" or ".." in glob.split("/") or not any(p.is_file() for p in root.glob(glob)):
            yield Finding("CI104", ".github/workflows/lint.yml", f"DOC_GLOBS invalid or unmatched {glob}")


def check(root):
    directory = root / ".github/workflows"
    docs = {}
    for path in sorted([*directory.glob("*.yml"), *directory.glob("*.yaml")]):
        doc = docs[path.name] = yaml.safe_load(path.read_text(encoding="utf-8"))
        rel = path.relative_to(root).as_posix()
        for name, job in doc["jobs"].items():
            if path.name in {"test.yml", "lint.yml"} and (doc.get("permissions") != {"contents": "read"}
                    or job.get("permissions", doc["permissions"]) != {"contents": "read"}):
                yield Finding("CI101", rel, f"{name}.permissions must be read-only")
            for step in (job, *job.get("steps", [])):
                if "uses" in step and not step["uses"].startswith("./") and not PINNED_SHA_RE.search(step["uses"]):
                    yield Finding("CI101", rel, f"{name}.uses unpinned action {step['uses']}")
    for error in lint_job(root, docs["lint.yml"]):
        yield error if isinstance(error, Finding) else Finding("CI102", ".github/workflows/lint.yml", error)

    codeql = docs["codeql.yml"]
    events = codeql.get("on", codeql.get(True))
    if (events.get("pull_request") != {"branches": ["main"]} or events.get("push") != events.get("pull_request")
            or codeql.get("concurrency") != {
                "group": "${{ github.workflow }}-${{ github.event_name }}-${{ github.event.pull_request.number || github.run_id }}",
                "cancel-in-progress": "${{ github.event_name == 'pull_request' }}",
            }):
        yield Finding("CI103", ".github/workflows/codeql.yml", "retain PR/main scans and cancel superseded PR runs")
    test, lint = docs["test.yml"], docs["lint.yml"]
    for prefix in ("actions/setup-python@", "astral-sh/setup-uv@"):
        pins = [{s["uses"] for job in d["jobs"].values() for s in job["steps"]
                 if s.get("uses", "").startswith(prefix)} for d in (test, lint)]
        if len(pins[0]) != 1 or pins[0] != pins[1]:
            yield Finding("CI101", ".github/workflows/lint.yml", f"{prefix} pin must match test.yml")
    if set(test["jobs"]) != {"pytest"} or test.get("on", test.get(True)) != {
        "workflow_dispatch": {"inputs": {"release_compatibility": {
            "description": "Run cross-platform regression for a release candidate", "type": "boolean", "default": False,
        }}}
    }:
        yield Finding("CI103", ".github/workflows/test.yml", "on must reserve release matrix for explicit dispatch")
    for file, job_name, expected_os, runs in (
        ("test.yml", "pytest", "${{ fromJSON(inputs.release_compatibility "
         """&& '["ubuntu-24.04", "windows-latest", "macos-latest"]' || '["ubuntu-24.04"]') }}""",
         ["uv sync --extra test", "uv run --no-sync pytest -n auto -q"]),
        ("lint.yml", "dependency-audit-scheduled", ["ubuntu-latest", "windows-latest"],
         [WORKFLOW_COMPILE_SCHEDULED_TEST_EXTRA_DEPS, WORKFLOW_LIVE_PIP_AUDIT]),
    ):
        job = docs[file]["jobs"][job_name]
        steps = job["steps"]
        setup = next((s for s in steps if s.get("uses", "").startswith("actions/setup-python@")), None)
        uv = next((s for s in steps if s.get("uses", "").startswith("astral-sh/setup-uv@")), None)
        if (not setup or not uv or job["strategy"]["matrix"] != {"os": expected_os, "python-version": PYTHONS}
                or job["runs-on"] != "${{ matrix.os }}" or steps.index(setup) >= steps.index(uv)
                or setup["with"]["python-version"] != "${{ matrix.python-version }}"
                or "${{ matrix.python-version }}" not in uv["with"]["cache-suffix"]
                or [step["run"].strip() for step in steps if "run" in step] != runs
                or (file == "lint.yml" and job.get("if") != "${{ github.event_name == 'schedule' }}")):
            yield Finding("CI103", f".github/workflows/{file}", f"{job_name} matrix, cache or run commands drifted")
    release = {s["name"]: s for s in docs["release.yml"]["jobs"]["release"]["steps"]}
    for name in ("Check if release already exists", "Generate release notes", "Create GitHub Release"):
        token = "${{ steps.version.outputs.tag }}"
        if release[name]["env"]["VERSION"] != token or token in release[name]["run"]:
            yield Finding("CI103", ".github/workflows/release.yml", f"{name} must pass VERSION as environment data")
    if (directory / "security.yml").exists():
        yield "security.yml must remain consolidated into lint.yml"
    requirements = (root / COMMITTED_AUDIT_REQUIREMENTS).read_text(encoding="utf-8")
    if requirements.startswith("#") or not all(k in requirements for k in ("--hash=sha256:", "pytest==", "pytest-cov==")):
        yield Finding("CI102", COMMITTED_AUDIT_REQUIREMENTS, "missing hashed test dependencies")
    contributing = (root / "CONTRIBUTING.md").read_text(encoding="utf-8")
    if LOCAL_REFRESH_TEST_EXTRA_DEPS not in contributing or LOCAL_PIP_AUDIT not in contributing:
        yield Finding("CI102", "CONTRIBUTING.md", "missing snapshot refresh or audit command")
    sync = (root / ".github/scripts/check_security_requirements.py").read_text(encoding="utf-8")
    for token in ("--generate-hashes", "--no-header"):
        if token not in sync:
            yield f"check_security_requirements.py missing {token}"
    for token in ("uv export", "--frozen", "--locked", "uv.lock", "/tmp/"):
        if token in sync or (token in ("uv export", "/tmp/") and token in contributing):
            yield f"unsupported audit input {token}"
