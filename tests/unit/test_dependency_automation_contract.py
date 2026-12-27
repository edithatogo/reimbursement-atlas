import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_renovate_is_dependency_automation() -> None:
    assert not (ROOT / ".github/dependabot.yml").exists()
    config = json.loads((ROOT / "renovate.json").read_text())
    rules = config.get("packageRules", [])
    assert any("typescript" in r.get("matchPackageNames", []) and r.get("allowedVersions") == "<7" for r in rules)
    assert any("ubuntu" in r.get("matchPackageNames", []) and r.get("allowedVersions") == "<26" for r in rules)
