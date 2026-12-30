from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from typer.testing import CliRunner

from carveout.cli import app

from .conftest import PACKS, REPO

EXAMPLES = REPO / "examples"
README = REPO / "README.md"
runner = CliRunner()


def _readme_rule_144_example() -> tuple[str, str, int]:
    """Extract verdict, decision_id, and exit code from the README worked example."""
    text = README.read_text(encoding="utf-8")
    match = re.search(
        r"```console\s*\n"
        r"\$ carveout check us-rule-144 --facts examples/rule-144-resale\.yaml "
        r"--no-require-approved\n"
        r"verdict: (\w+)\n.*?\ndecision_id: ([0-9a-f]{64})\n.*?\n\$ echo \$\?\n(\d+)\n```",
        text,
        re.DOTALL,
    )
    assert match is not None, "Could not find worked Rule 144 console block in README.md"
    verdict, decision_id, exit_code = match.groups()
    return verdict, decision_id, int(exit_code)


def test_every_example_yaml_file_is_covered() -> None:
    assert {p.name for p in EXAMPLES.glob("*.yaml")} == {
        "eu-mica-promotion.yaml",
        "rule-144-resale.yaml",
    }


def test_rule_144_example_matches_readme_worked_example() -> None:
    expected_verdict, expected_decision_id, expected_exit_code = _readme_rule_144_example()
    facts_file = str(EXAMPLES / "rule-144-resale.yaml")
    pack_path = str(PACKS / "us-rule-144")

    res = runner.invoke(app, ["check", pack_path, "--facts", facts_file, "--no-require-approved"])
    assert res.exit_code == expected_exit_code, res.output
    assert f"verdict: {expected_verdict}" in res.output
    assert f"decision_id: {expected_decision_id}" in res.output
    assert "us.144.d.holding_period" in res.output

    res_json = runner.invoke(
        app, ["check", pack_path, "--facts", facts_file, "--no-require-approved", "--json"]
    )
    assert res_json.exit_code == expected_exit_code, res_json.output
    payload = json.loads(res_json.output)
    assert payload["verdict"] == expected_verdict.lower()
    assert payload["decision_id"] == expected_decision_id

    # Without --no-require-approved, draft rules escalate (exit code 4).
    default_res = runner.invoke(app, ["check", pack_path, "--facts", facts_file])
    assert default_res.exit_code == 4, default_res.output
    assert "verdict: ESCALATE" in default_res.output


def test_eu_mica_promotion_example_produces_documented_violation() -> None:
    facts_file = str(EXAMPLES / "eu-mica-promotion.yaml")
    pack_path = str(PACKS / "eu-mica-crypto")

    res = runner.invoke(app, ["check", pack_path, "--facts", facts_file, "--no-require-approved"])
    assert res.exit_code == 3, res.output
    assert "verdict: VIOLATION" in res.output

    res_json = runner.invoke(
        app, ["check", pack_path, "--facts", facts_file, "--no-require-approved", "--json"]
    )
    assert res_json.exit_code == 3, res_json.output
    payload = json.loads(res_json.output)
    assert payload["verdict"] == "violation"
    assert len(payload["decision_id"]) == 64


def _readme_python_snippet() -> str:
    """The README's Python snippet: the one that shows carveout deciding."""
    blocks = re.findall(r"```python\n(.*?)```", README.read_text(encoding="utf-8"), re.DOTALL)
    assert len(blocks) == 1, f"expected one Python snippet in README.md, found {len(blocks)}"
    return blocks[0]


def test_readme_python_snippet_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The README snippet must run as written against the installed package, not just read well.

    It is executed from an empty directory, so a pack id resolves the way it does for someone who
    installed carveout (bundled packs, no checkout), and every line of it has to work.
    """
    snippet = _readme_python_snippet()
    monkeypatch.chdir(tmp_path)
    exec(compile(snippet, "README.md", "exec"), {})
    printed = capsys.readouterr().out.splitlines()
    assert printed[0] == "escalate False"
    assert re.fullmatch(r"[0-9a-f]{64}", printed[1]), printed
