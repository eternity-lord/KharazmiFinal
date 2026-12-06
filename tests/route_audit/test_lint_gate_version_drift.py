"""Version drift is informational; all other lint findings stay enforced."""
import importlib.util
import json
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "KharazmiAdmin" / "lint_gate.py"
spec = importlib.util.spec_from_file_location("android_lint_gate", SCRIPT)
lint_gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lint_gate)


def stats(counts):
    return {
        "by_id": counts,
        "total": sum(counts.values()),
        "distinct_ids": len(counts),
        "severity_of": dict.fromkeys(counts, "Warning"),
        "per_severity": {"Warning": sum(counts.values())},
        "report": "fixture.xml",
    }


def test_version_drift_is_informational_and_other_ids_remain_locked(tmp_path, capsys):
    base = {"GradleDependency": 18, "StringFormatMatches": 2}
    baseline = tmp_path / "baseline.json"
    baseline.write_text(json.dumps({"by_id": base, "total": 20, "distinct_ids": 2}))
    drift = dict.fromkeys(lint_gate.VERSION_DRIFT_IDS, 10)
    assert lint_gate.cmd_check(stats({**drift, "StringFormatMatches": 2}), str(baseline)) == 0
    output = capsys.readouterr().out
    assert "enforced total: baseline=2 now=2" in output
    for name in lint_gate.VERSION_DRIFT_IDS:
        assert f"INFO version drift {name}" in output
    assert lint_gate.cmd_check(stats({**drift, "StringFormatMatches": 3}), str(baseline)) == 1
    assert lint_gate.cmd_check(stats({**drift, "StringFormatMatches": 2, "NewIssue": 1}), str(baseline)) == 1
