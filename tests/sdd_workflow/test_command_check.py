"""Tests for the Python-only Core prerequisites."""

import pytest
from typer.testing import CliRunner

from sdd_workflow import app, command_check
from tests.conftest import strip_ansi


@pytest.mark.parametrize("missing", [None, "uv", "uvx", "git"])
def test_check_requires_only_core_tools(monkeypatch, missing):
    available = {"uv", "uvx", "git"} - {missing}
    monkeypatch.setattr(command_check.shutil, "which", lambda name: name if name in available else None)

    result = CliRunner().invoke(app, ["check"])

    if missing:
        assert result.exit_code == 1
        assert f"Missing Core prerequisites: {missing}" in result.stderr
    else:
        assert result.exit_code == 0, result.output


def test_check_rejects_removed_script_option():
    result = CliRunner().invoke(app, ["check", "--script", "sh"])

    assert result.exit_code == 2
    assert "No such option: --script" in strip_ansi(result.stderr)
