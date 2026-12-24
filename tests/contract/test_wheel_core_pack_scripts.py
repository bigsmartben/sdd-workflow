"""Keep the wheel's project-script package mapping in the routine test suite."""

import tomllib
from pathlib import Path


def test_wheel_force_includes_only_python_project_scripts():
    pyproject = Path(__file__).resolve().parents[2] / "pyproject.toml"
    with pyproject.open("rb") as stream:
        config = tomllib.load(stream)
    force_include = config["tool"]["hatch"]["build"]["targets"]["wheel"]["force-include"]

    assert {
        source: dest for source, dest in force_include.items()
        if source.startswith("scripts/") or dest.startswith("sdd_workflow/core_pack/scripts/")
    } == {"scripts/python": "sdd_workflow/core_pack/scripts/python"}
