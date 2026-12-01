"""Stage 3 tests (no live agent): isolation check on real init events, JSON extraction, step summaries."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from agents.runner import check_isolation, clean_env, extract_json, summarize_result  # noqa: E402

FIX = Path(__file__).parent / "fixtures"


def load(name):
    return json.loads((FIX / name).read_text(encoding="utf-8"))


def test_isolation_rejects_init_with_spec_flags_only():
    """Real init event from the first stage-3 run: user skills, Gmail/Docs connectors, built-in tools."""
    problems = check_isolation(load("init_before.json"))
    text = " ".join(problems)
    assert "skills" in text and "Gmail" in text and "Glob" in text


def test_isolation_accepts_init_with_isolation_flags():
    assert check_isolation(load("init_after.json")) == []


def test_isolation_rejects_extra_builtin_tool():
    init = load("init_after.json")
    init["tools"] = init["tools"] + ["StructuredOutput"]     # what --json-schema adds
    assert check_isolation(init)


def test_clean_env_drops_editor_and_session_vars(monkeypatch):
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "x")
    monkeypatch.setenv("VSCODE_PID", "1")
    monkeypatch.setenv("PATH_KEEP_ME", "1")
    env = clean_env()
    assert "CLAUDE_CODE_SESSION_ID" not in env and "VSCODE_PID" not in env and "PATH_KEEP_ME" in env


def test_extract_json():
    assert extract_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert extract_json('some text\n{"a": {"b": 2}}') == {"a": {"b": 2}}
    assert extract_json("```json\n{broken\n```") is None
    assert extract_json(None) is None


def test_summaries_hebrew():
    assert summarize_result("get_incident_history", {"count": 2, "incidents": [{"id": "INC-0024"}, {"id": "INC-0033"}]}) \
        == "נמצאו 2 תקלות קודמות: INC-0024, INC-0033"
    assert summarize_result("search_manual", {"sections": [{"id": "A-THERMAL"}]}) == "סעיפים: A-THERMAL"
    assert summarize_result("get_readings", {"error": "Range too long"}).startswith("שגיאה")
