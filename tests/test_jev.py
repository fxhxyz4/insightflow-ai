import json
import sqlite3

import pytest
import requests

from config.config import CATEGORIES
from config.env import load_env
from src import run_daily
from src.classify import resolve_classifier
from src.jev import JevClassifier, JevClient, JevError
from tests.fakes import make_db


class FakeResp:
    def __init__(self, status, body):
        self.status_code, self._body = status, body
        self.text = json.dumps(body)

    def json(self):
        return self._body


class FakeSession:
    def __init__(self, fail_first=0, status=200, confidence=0.9):
        self.calls, self.fail_first, self.status, self.confidence = [], fail_first, status, confidence

    def post(self, url, json=None, headers=None, timeout=None):
        self.calls.append({"url": url, "json": json, "headers": headers})
        if self.fail_first:
            self.fail_first -= 1
            return FakeResp(503, {"detail": "busy"})
        if self.status != 200:
            return FakeResp(self.status, {"detail": "bad key"})
        options = list(json["questions"]["category"]["criteria"])
        choice = next((c for c in options if c in json["state"]), options[0])
        probs = {c: (0.9 if c == choice else 0.1 / (len(options) - 1)) for c in options}
        return FakeResp(
            200,
            {
                "model": "jev-1.13.0",
                "usage": {"input_tokens": 120, "output_tokens": 1},
                "answers": {
                    "category": {
                        "type": "choice",
                        "choice": choice,
                        "confidence": self.confidence,
                        "probabilities": probs,
                    }
                },
            },
        )


def client(session, **kw):
    return JevClient(api_key="test-key", base_url="https://jev.test/", session=session, retries=2, **kw)


def test_request_shape_and_prediction(monkeypatch):
    monkeypatch.setattr("src.jev.time.sleep", lambda s: None)
    s = FakeSession()
    clf = JevClassifier(client(s, model="jev-1.13"))
    assert clf.predict(["Markets fall: economics story", "New design system"]) == ["economics", "design"]
    call = s.calls[0]
    assert call["url"] == "https://jev.test/v1/systemone"
    assert call["headers"]["Authorization"] == "Bearer test-key"
    assert call["json"]["model"] == "jev-1.13"
    q = call["json"]["questions"]["category"]
    assert q["type"] == "choice" and list(q["criteria"]) == CATEGORIES
    assert clf.model_version == "jev-1.13.0" and clf.input_tokens == 240 and clf.details[0]["confidence"] == 0.9


def test_other_option_and_confidence_threshold(monkeypatch):
    s = FakeSession(confidence=0.3)
    clf = JevClassifier(client(s), allow_other=True, min_confidence=0.5)
    assert clf.predict(["science news"]) == ["other"]  # впевненість 0.3 < 0.5
    assert "other" in s.calls[0]["json"]["questions"]["category"]["criteria"]
    assert JevClassifier(client(FakeSession(confidence=0.3)), allow_other=False, min_confidence=0.5).predict(
        ["science"]
    ) == ["science"]


def test_parallel_keeps_order():
    texts = [f"{c} item" for c in CATEGORIES] * 3
    assert JevClassifier(client(FakeSession()), workers=4).predict(texts) == [t.split()[0] for t in texts]


def test_retries_then_errors(monkeypatch):
    monkeypatch.setattr("src.jev.time.sleep", lambda s: None)
    s = FakeSession(fail_first=2)
    assert JevClassifier(client(s)).predict_one("world news") == "world" and len(s.calls) == 3
    with pytest.raises(JevError, match="HTTP 401"):
        JevClassifier(client(FakeSession(status=401))).predict_one("x")


def test_network_error_is_wrapped(monkeypatch):
    monkeypatch.setattr("src.jev.time.sleep", lambda s: None)

    class Down:
        def post(self, *a, **k):
            raise requests.ConnectionError("no route")

    with pytest.raises(JevError, match="мережа"):
        JevClassifier(client(Down())).predict_one("x")


def test_missing_key():
    with pytest.raises(JevError, match="TYPESAFE_API_KEY"):
        JevClient()


def test_auto_resolution(monkeypatch):
    assert resolve_classifier("auto") == "baseline"
    monkeypatch.setenv("TYPESAFE_API_KEY", "k")
    assert resolve_classifier("auto") == "jev" and resolve_classifier("phi") == "phi"


def test_run_daily_falls_back_to_baseline_when_jev_down(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("TYPESAFE_API_KEY", "k")
    monkeypatch.setenv("TYPESAFE_BASE_URL", "http://127.0.0.1:9")
    monkeypatch.setattr("src.jev.JEV_DEFAULTS", {"base_url": "x", "model": "jev", "timeout": 1, "retries": 0})
    db = make_db(tmp_path / "t.db", n=120)
    conn = sqlite3.connect(db)
    conn.execute("UPDATE articles SET category = NULL")
    conn.commit()
    conn.close()
    out = run_daily.run(model="auto", do_ingest=False, db_path=db, reports_dir=tmp_path / "rep")
    assert out.exists() and "метод: baseline" in capsys.readouterr().out
    assert sqlite3.connect(db).execute("SELECT COUNT(*) FROM articles WHERE category IS NULL").fetchone()[0] == 0


def test_load_env(tmp_path, monkeypatch):
    p = tmp_path / ".env"
    p.write_text("# c\nTYPESAFE_API_KEY='abc'\nexport RUN_AT=07:00 # comment\nMODEL=phi\nEMPTY=\n", encoding="utf-8")
    monkeypatch.setenv("MODEL", "baseline")
    monkeypatch.delenv("RUN_AT", raising=False)
    monkeypatch.delenv("EMPTY", raising=False)
    load_env(p)
    import os

    assert os.environ["TYPESAFE_API_KEY"] == "abc" and os.environ["RUN_AT"] == "07:00"
    assert os.environ["MODEL"] == "baseline"
    for k in ("RUN_AT", "EMPTY"):
        monkeypatch.delenv(k, raising=False)
