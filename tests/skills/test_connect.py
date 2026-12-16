import importlib.util
import json
from pathlib import Path

import pytest

from specify_cli.file_helper import FileHelper

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("connect", ROOT / "skills/sdd-init/connect.py")
connect = importlib.util.module_from_spec(spec)
spec.loader.exec_module(connect)


@pytest.mark.parametrize("host", ["codex", "claude"])
def test_merge_upgrade_remove(tmp_path, host):
    path, events = connect.HOSTS[host]
    config = tmp_path / path
    config.parent.mkdir()
    user = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "mine"}]}]}, "other": 17}
    config.write_text(json.dumps(user))
    core = tmp_path / ".sdd/core.json"
    core.parent.mkdir()
    with FileHelper(tmp_path) as files:
        for pin in ("pin1", "pin2"):
            core.write_text(json.dumps({"source": pin}))
            with pytest.raises(ValueError):
                connect.configure(files, host, "check", pin, pin.encode())
            assert connect.configure(files, host, "install", pin, pin.encode())["config_changed"]
            before = config.read_bytes()
            assert not connect.configure(files, host, "install", pin, pin.encode())["config_changed"]
            connect.configure(files, host, "check", pin, pin.encode())
            assert config.read_bytes() == before
            hooks = json.loads(before)["hooks"]
            assert set(hooks) == set(events)
            assert len(hooks["Stop"]) == 2
            assert pin in hooks["Stop"][1]["hooks"][0]["command"]
        # A user can add another handler after ours without changing its order.
        changed = json.loads(config.read_bytes())
        extra = {"hooks": [{"type": "command", "command": "later"}]}
        changed["hooks"]["Stop"].append(extra)
        config.write_text(json.dumps(changed))
        user["hooks"]["Stop"].append(extra)
        assert not connect.configure(files, host, "check", pin, pin.encode())["config_changed"]
        (tmp_path / connect.GUARD).write_bytes(b"custom")
        with pytest.raises(ValueError, match="edited"):
            connect.configure(files, host, "install", pin, b"new")
        connect.configure(files, host, "remove", pin, b"new")
        assert json.loads(config.read_bytes()) == user
        assert (tmp_path / connect.GUARD).read_bytes() == b"custom"


@pytest.mark.parametrize("raw", [b"{", b'{"hooks": []}', b'{"hooks":{"Stop": false}}',
                                 b'{"hooks": {}, "hooks": {}}'])
def test_bad_configuration_preserved(tmp_path, raw):
    config = tmp_path / ".codex/hooks.json"
    config.parent.mkdir()
    config.write_bytes(raw)
    (tmp_path / ".sdd").mkdir()
    (tmp_path / ".sdd/core.json").write_text('{"source":"pin"}')
    with FileHelper(tmp_path) as files, pytest.raises(ValueError):
        connect.configure(files, "codex", "install", "pin", b"guard")
    assert config.read_bytes() == raw
    assert not (tmp_path / connect.GUARD).exists()


def test_reject_shell_interpolation(tmp_path):
    with pytest.raises(ValueError):
        connect.command(tmp_path, "$(echo)")
