"""Tests for the replay drift check (the guard that stops us showing numbers for the wrong dataset)."""
from src.replay import check_drift


def _task(i, answer="2", fmt="int"):
    return {"task_id": f"t{i}", "answer": int(answer) if fmt == "int" else answer, "answer_format": fmt}


def _row(i, raw, correct, status="ok"):
    return {"task_id": f"t{i}", "raw": raw, "correct": correct, "status": status}


def test_no_drift_when_dataset_matches():
    tasks = [_task(1, "2"), _task(2, "3")]
    saved = [_row(1, "2", True), _row(2, "5", False)]
    assert check_drift(tasks, saved) == ([], [])


def test_drift_detected_when_an_answer_changed():
    tasks = [_task(1, "9")]                              # dataset now says the answer is 9
    saved = [_row(1, "2", True)]                         # but we saved "2 was correct"
    missing, changed = check_drift(tasks, saved)
    assert changed == ["t1"] and missing == []


def test_drift_detected_when_task_is_missing():
    assert check_drift([_task(1)], [_row(7, "2", True)])[0] == ["t7"]


def test_api_errors_are_ignored_by_the_check():
    assert check_drift([_task(1)], [_row(1, "", False, status="error")]) == ([], [])
