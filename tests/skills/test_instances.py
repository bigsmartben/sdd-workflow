"""Project-local instance lifecycle through the installed sdd-init helper."""

import json
import runpy
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
import yaml

from sdd_workflow.command_install import install_init_skill
from sdd_workflow.core.install import core_install
from sdd_workflow.core.roles import REQUIRED_ROLES, load_role_registry
from sdd_workflow.file_helper import FileHelper

SCRIPT = Path(__file__).parents[2] / "skills/sdd-init/instances.py"

MODELS = {"large": ["high", "xhigh"], "main": ["high"], "small": ["low"]}
CHOICES = ["--tier", "flagship=large", "--tier", "standard=main", "--tier", "fast=small"]


@pytest.fixture
def invoke(tmp_path):
    core_install(tmp_path, source="test-pin")
    skill = install_init_skill(tmp_path / "global", "test-pin")

    def run(action, client="codex", *args, models=MODELS, error=None):
        command = [sys.executable, "-I", str(skill.with_name("instances.py")), action, "--client", client]
        if models is not None:
            command.extend(["--inventory", json.dumps(models)])
        result = subprocess.run([*command, *args], cwd=tmp_path, capture_output=True, text=True)
        if error:
            assert result.returncode == 1 and error in result.stderr, result
            return
        assert result.returncode == 0, result.stderr
        return json.loads(result.stdout)

    return run


def test_contract_and_local_discovery(tmp_path, invoke, monkeypatch):
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    models = [{"slug": model, "visibility": visibility,
               "supported_reasoning_levels": [{"effort": "high"}]}
              for model, visibility in [("seen", "list"), ("hidden", "hide")]]
    (tmp_path / "models_cache.json").write_text(json.dumps({"models": models}))
    result = invoke("discover", models=None)
    assert result["models"] == {"seen": ["high"]}
    assert result["requirements"] == {
        "sdd-analyst": ["flagship", "high"],
        "sdd-architect": ["flagship", "xhigh"],
        "sdd-planner": ["flagship", "high"],
        "sdd-implementer": ["standard", "high"],
        "sdd-qa": ["flagship", "xhigh"],
    }
    assert result["current"] is None
    invoke("discover", "copilot", models=None, error="picker")


@pytest.mark.parametrize("field", ["reasoning_effort", "model_tier"])
def test_reject_invalid_contract(tmp_path, field):
    contract = Path(__file__).parents[2] / "contracts/roles.json"
    data = json.loads(contract.read_text(encoding="utf-8"))
    data["roles"]["sdd-qa"][field] = "unknown"
    (tmp_path / "roles.json").write_text(json.dumps(data))
    with pytest.raises(ValueError, match=field):
        load_role_registry(tmp_path)


def test_multiple_clients_and_refresh(tmp_path, invoke):
    plan = invoke("plan", "codex", *CHOICES)
    assert not (tmp_path / ".codex").exists()
    assert invoke("apply", "codex", *CHOICES) == plan
    assert invoke("check")["changed"] == []
    assert invoke("apply", "codex", *CHOICES)["changed"] == []
    for name in REQUIRED_ROLES:
        path = tmp_path / f".codex/agents/{name}.toml"
        data = tomllib.loads(path.read_text(encoding="utf-8"))
        assert data["model"] == ("main" if name == "sdd-implementer" else "large")
        assert data["model_reasoning_effort"] == ("xhigh" if name in ("sdd-architect", "sdd-qa") else "high")
        assert f".sdd/roles/{name}.md" in data["developer_instructions"]
    for client, path in (("agy", ".agents/agents/sdd-qa.md"), ("copilot", ".github/agents/sdd-qa.agent.md")):
        invoke("apply", client, *CHOICES)
        role = invoke("check", client)["instances"]["roles"]["sdd-qa"]
        header = yaml.safe_load((tmp_path / path).read_text(encoding="utf-8").split("---")[1])
        if client == "agy":
            assert header["model"] == "inherit"
            assert role["model_id"] == "large-xhigh"
        else:
            assert header["model"] == "large" and header["reasoning-effort"] == "xhigh"
    invoke("apply", "codex", "--tier", "flagship=large", "--tier", "standard=large")
    assert invoke("check")["instances"]["roles"]["sdd-implementer"]["model"] == "large"
    invoke("remove", models=None)
    assert not list((tmp_path / ".codex/agents").glob("*.toml"))
    assert invoke("check", "agy")["changed"] == []
    assert invoke("check", "copilot")["changed"] == []


def test_reject_silent_fallback_and_preserve_edits(tmp_path, invoke):
    limited = dict(MODELS, large=["high"])
    invoke("apply", "codex", *CHOICES, models=limited, error="sdd-qa")
    invoke("apply", "codex", *CHOICES, "--tier", "fast=main", error="duplicate")
    invoke("apply", "codex", *CHOICES, models={"main": ["high"]}, error="Unavailable")
    assert not (tmp_path / ".codex").exists()
    overrides = ["--effort", "sdd-architect=high", "--effort", "sdd-qa=high"]
    result = invoke("apply", "codex", *CHOICES, *overrides, models=limited)
    qa = result["instances"]["roles"]["sdd-qa"]
    assert (qa["requested_effort"], qa["effort"]) == ("xhigh", "high")
    path = tmp_path / ".codex/agents/sdd-analyst.toml"
    path.unlink()
    invoke("check", error="Missing")
    assert invoke("apply", "codex", *CHOICES, *overrides)["changed"] == [".codex/agents/sdd-analyst.toml"]
    before = path.read_bytes()
    edited = tmp_path / ".codex/agents/sdd-qa.toml"
    edited.write_text("custom")
    invoke("apply", "codex", *CHOICES, error="modified")
    invoke("remove", error="modified")
    assert edited.read_text() == "custom" and path.read_bytes() == before


def test_early_conflicts(tmp_path, invoke):
    agents = tmp_path / ".github/agents"
    agents.mkdir(parents=True)
    legacy = agents / "sdd-qa.md"
    legacy.write_text("old")
    invoke("apply", "copilot", *CHOICES, error="Duplicate")
    legacy.rename(agents / "sdd-qa.agent.md")
    invoke("apply", "copilot", *CHOICES, error="Unmanaged")
    assert len(list(agents.iterdir())) == 1


def test_agy_inventory(monkeypatch):
    helper = runpy.run_path(str(SCRIPT))

    def models(command, **kwargs):
        assert command == ["agy", "models"]
        return subprocess.CompletedProcess(command, 0, "family-x-high  X High\nfamily-x-xhigh  X Extra\nunknown\n")

    monkeypatch.setattr(subprocess, "run", models)
    assert helper["discover"]("agy", {}) == {"family-x": ["high", "xhigh"]}


def test_roll_back_partial_refresh(tmp_path, invoke, monkeypatch):
    invoke("apply", "codex", *CHOICES)
    helper = runpy.run_path(str(SCRIPT))
    original = FileHelper.write_bytes

    def fail_one_write(self, path, data, **kwargs):
        if Path(path).stem == "sdd-planner":
            raise OSError("simulated failure")
        return original(self, path, data, **kwargs)

    monkeypatch.setattr(FileHelper, "write_bytes", fail_one_write)
    with FileHelper(tmp_path) as files, pytest.raises(OSError, match="simulated failure"):
        helper["update"](files, "codex", "apply", dict(MODELS, new=["high", "xhigh"]),
                         {"flagship": "new", "standard": "main"}, {})
    assert invoke("check")["changed"] == []


@pytest.mark.parametrize("target", ["sdd-planner.toml", "codex.instances.json"])
def test_partial_initial_write_can_be_retried(tmp_path, invoke, monkeypatch, target):
    helper = runpy.run_path(str(SCRIPT))
    original = FileHelper.create_bytes

    def partial_write(self, path, data, **kwargs):
        if Path(path).name == target:
            original(self, path, data[:8], **kwargs)
            raise OSError("simulated short write")
        return original(self, path, data, **kwargs)

    monkeypatch.setattr(FileHelper, "create_bytes", partial_write)
    with FileHelper(tmp_path) as files:
        files.mkdir(".sdd/connection", exist_ok=True)
        with pytest.raises(OSError, match="simulated short write"):
            helper["update"](files, "codex", "apply", MODELS,
                             {"flagship": "large", "standard": "main"}, {})
    assert not list((tmp_path / ".codex/agents").iterdir())
    assert not (tmp_path / ".sdd/connection/codex.instances.json").exists()
    invoke("apply", "codex", *CHOICES)
    assert invoke("check")["changed"] == []


def test_preserve_destination_created_during_staging(tmp_path, monkeypatch):
    helper = runpy.run_path(str(SCRIPT))
    original = FileHelper.move_noreplace
    target = Path("sdd-qa.toml")

    def concurrent_create(self, source, destination):
        self.create_bytes(destination, b"user content")
        original(self, source, destination)

    monkeypatch.setattr(FileHelper, "move_noreplace", concurrent_create)
    with FileHelper(tmp_path) as files:
        with pytest.raises(FileExistsError):
            helper["replace"](files, target, None, b"generated")
        assert files.read_bytes(target) == b"user content"
    assert list(tmp_path.iterdir()) == [tmp_path / target]
