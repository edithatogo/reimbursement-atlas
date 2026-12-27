"""Contracts for dependency automation and scheduled tool availability."""

from __future__ import annotations

import json
import tomllib
from shlex import split

import yaml

from reimburse_atlas.registry import project_root


def test_python_runtime_sync_uses_the_locked_prerelease_policy() -> None:
    """A locked CI sync cannot change the resolver policy recorded in uv.lock."""
    root = project_root()
    workflow = yaml.safe_load((root / ".github/workflows/ci.yml").read_text(encoding="utf-8"))
    steps = workflow["jobs"]["python315-runtime"]["steps"]
    commands = [split(step["run"]) for step in steps if step.get("name") == "Sync dependencies"]
    assert len(commands) == 1
    command = commands[0]
    assert command[:2] == ["uv", "sync"]
    assert "--locked" in command
    config = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    lock = tomllib.loads((root / "uv.lock").read_text(encoding="utf-8"))
    policy = config.get("tool", {}).get("uv", {}).get("prerelease", "if-necessary")
    for index, argument in enumerate(command):
        if argument.startswith("--prerelease="):
            policy = argument.partition("=")[2]
        elif argument == "--prerelease":
            policy = command[index + 1]
    assert policy == lock.get("options", {}).get("prerelease", "if-necessary")


def test_ruff_pins_match_between_uv_and_pixi() -> None:
    """Local Pixi linting and uv CI must use the same pinned Ruff version."""
    root = project_root()
    config = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    uv_pin = next(
        dependency.removeprefix("ruff")
        for dependency in config["project"]["optional-dependencies"]["dev"]
        if dependency.startswith("ruff==")
    )
    assert config["tool"]["pixi"]["dependencies"]["ruff"] == uv_pin
    uv_lock = tomllib.loads((root / "uv.lock").read_text(encoding="utf-8"))
    assert next(
        package["version"] for package in uv_lock["package"] if package["name"] == "ruff"
    ) == uv_pin.removeprefix("==")


def test_renovate_is_dependency_automation() -> None:
    """Only Renovate updates dependencies and both compatibility holds remain in effect."""
    root = project_root()
    assert not (root / ".github/dependabot.yml").exists()
    config = json.loads((root / "renovate.json").read_text(encoding="utf-8"))
    for package, limit in (("typescript", "<7"), ("ubuntu", "<26")):
        assert any(
            package in rule.get("matchPackageNames", []) and rule.get("allowedVersions") == limit
            for rule in config["packageRules"]
        )


def test_default_pixi_environment_installs_mutation_runner() -> None:
    """The scheduled Pixi mutation task must include its executable."""
    pyproject = (project_root() / "pyproject.toml").read_text(encoding="utf-8")
    section = pyproject.split("[tool.pixi.feature.mutation.pypi-dependencies]", 1)[1].split(
        "\n[", 1
    )[0]
    assert 'mutmut = ">=3.7.0"' in section
    assert 'mutation = { features = ["mutation"], solve-group = "default" }' in pyproject
    workflow = (project_root() / ".github/workflows/mutation-nightly.yml").read_text(
        encoding="utf-8"
    )
    assert "pixi run --environment mutation mutation" in workflow


def test_mutation_workspace_copies_test_runtime_dependencies() -> None:
    """Mutmut's isolated workspace must contain modules imported by unit tests."""
    config = tomllib.loads((project_root() / "pyproject.toml").read_text(encoding="utf-8"))
    mutation = config["tool"]["mutmut"]
    assert mutation["source_paths"] == ["src/reimburse_atlas"]
    copied = set(mutation["also_copy"])
    assert {".github", "apps", "conductor", "data", "docs", "schema", "scripts"} <= copied
    assert {".zenodo.json", "ARTIFACT_MANIFEST.json", "CITATION.cff"} <= copied
    assert "mutate_only_covered_lines" not in mutation
