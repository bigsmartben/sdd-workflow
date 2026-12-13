"""Helpers for exercising installed Python project scripts."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PY_DIR = PROJECT_ROOT / "scripts" / "python"


def make_repo(tmp_path: Path, name: str = "proj") -> Path:
    repo = tmp_path / name
    (repo / ".specify").mkdir(parents=True)
    return repo


def install_scripts(repo: Path, script: str) -> None:
    path = repo / ".specify" / "scripts" / "python"
    path.mkdir(parents=True, exist_ok=True)
    for name in ("common.py", script.replace("-", "_") + ".py"):
        shutil.copy(PY_DIR / name, path / name)


def clean_env() -> dict[str, str]:
    return {
        key: value for key, value in os.environ.items()
        if not key.startswith("SPECIFY_") and key not in {"PYTHONPATH", "PYTHONIOENCODING"}
    }


def py_cmd(repo: Path, script: str, *args: str) -> list[str]:
    return [
        sys.executable, "-X", "utf8",
        str(repo / ".specify" / "scripts" / "python" / (script.replace("-", "_") + ".py")),
        *args,
    ]


def run(cmd: list[str], repo: Path, env: dict[str, str] | None = None, timeout: float = 30):
    return subprocess.run(
        cmd, cwd=repo, capture_output=True, encoding="utf-8", check=False,
        env=clean_env() if env is None else env, timeout=timeout,
    )


def json_stdout(result):
    return json.loads(result.stdout)


def write_feature_json(repo: Path, feature_directory: str = "specs/001-my-feature") -> None:
    (repo / ".specify" / "feature.json").write_text(
        json.dumps({"feature_directory": feature_directory}, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
