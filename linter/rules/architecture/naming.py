"""Detect retired names in versioned files outside historical records."""

import re
import subprocess


EXCLUDED_EXACT = {
    "linter/rules/architecture/naming.py",
    "NOTICE.md",
    "LICENSE",
    "CHANGELOG.md",
    "docs/upgrade.md",
    "tests/core/test_naming_cutover_guard.py",
}
EXCLUDED_PREFIXES = ("docs/workflows/evidence/archive/",)

FORBIDDEN_GLOBAL_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("specify_cli", re.compile(r"\bspecify_cli\b")),
    ("specify-cli", re.compile(r"\bspecify-cli\b")),
    ("speckit.", re.compile(r"\bspeckit\.")),
    ("__SPECKIT_COMMAND_", re.compile(r"__SPECKIT_COMMAND_")),
    ("SPECKIT_", re.compile(r"\bSPECKIT_")),
    ("SPECIFY_INIT_DIR", re.compile(r"\bSPECIFY_INIT_DIR\b")),
    ("SPECIFY_FEATURE", re.compile(r"\bSPECIFY_FEATURE")),
    ("speckit_version", re.compile(r"\bspeckit_version\b")),
    ("github-spec-kit", re.compile(r"\bgithub-spec-kit\b")),
    ("Spec Kit", re.compile(r"\bSpec Kit\b")),
    ("IntegrationManifest", re.compile(r"\bIntegrationManifest\b")),
    (".sdd/integrations", re.compile(r"\.sdd/integrations\b")),
)

SDD_IMPLEMENT_ALLOWED_FILES = {
    "contracts/roles.json",
    "src/sdd_workflow/core/roles.py",
    "docs/upgrade.md",
}


def check(root):
    for path in ("src/specify_cli", "tests/specify_cli", "tests/skills/test_speckit_connection.py",
                 "skills/sdd-init/adapt_roles.py", "tests/skills/test_adapt_roles.py"):
        if (root / path).exists():
            yield f"{path} is retired"
    for path in ("src/sdd_workflow", "tests/sdd_workflow", "tests/skills/test_sdd_connection.py",
                 "skills/sdd-init/SKILL.md", "skills/sdd-init/guard.py", "skills/sdd-init/verify.py"):
        if not (root / path).exists():
            yield f"{path} is missing"
    if not (root / ".git").exists():
        return
    retired_adapter_patterns = (
        ("adapt_roles", re.compile(r"\badapt_roles(?:\.py)?\b")),
        ("harness-roles.manifest.json", re.compile(r"harness-roles\.manifest\.json")),
        (".sdd/skills/", re.compile(r"\.sdd/skills/")),
        ("codebuddy adapter", re.compile(r"\.codebuddy/(?:agents|skills)")),
    )
    retired_adapter_negative_tests = {
        "linter/rules/architecture/naming.py",
        "tests/contract/test_core_wheel.py",
        "tests/core/test_naming_cutover_guard.py",
        "tests/sdd_workflow/core/test_install.py",
        "tests/sdd_workflow/test_command_install.py",
        "tests/skills/test_verify.py",
    }
    tracked = subprocess.check_output(
        ["git", "ls-files", "-z"], cwd=root, text=True, encoding="utf-8"
    ).split("\0")
    violations: list[str] = []
    role_re = re.compile(r"\bsdd-implement\b")

    for rel in tracked:
        if rel.startswith(EXCLUDED_PREFIXES):
            continue
        path = root / rel
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        patterns = () if rel in EXCLUDED_EXACT else FORBIDDEN_GLOBAL_PATTERNS
        if rel != "CHANGELOG.md" and rel not in retired_adapter_negative_tests:
            patterns += retired_adapter_patterns
        for label, pat in patterns:
            for match in pat.finditer(text):
                line = text.count("\n", 0, match.start()) + 1
                violations.append(f"{rel}:{line}: residual {label!r}")
        if rel not in EXCLUDED_EXACT | SDD_IMPLEMENT_ALLOWED_FILES:
            for match in role_re.finditer(text):
                line = text.count("\n", 0, match.start()) + 1
                violations.append(f"{rel}:{line}: residual 'sdd-implement'")

    yield from violations
