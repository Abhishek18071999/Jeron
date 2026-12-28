import json
from dataclasses import replace

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.api import explain as api
from app.explain.agents import Agent, panel
from app.main import app
from app.models import Explanation
from tests.conftest import requires_db
from tests.test_alerts_db import empty_session as empty_session  # noqa: F401
from tests.test_explain_db import FakeWriter
from tests.test_research_agents import sample_brief

pytestmark = requires_db


def answer(*ids):
    return json.dumps({"points": [{"text": "Check the cited filing.", "facts": list(ids)}]})


def test_reviewer_uses_current_accepted_specialists_only(empty_session, monkeypatch):
    db = empty_session
    b = sample_brief()
    writer = FakeWriter(answer("F1"))
    monkeypatch.setattr(api, "_brief", lambda *args: b)
    monkeypatch.setattr(api, "make_writer", lambda settings: writer)
    client = TestClient(app)
    url = "/stocks/ABC/research-agents"

    def run(role):
        r = client.post(url, json={"role": role})
        assert r.status_code == 200, r.text
        return {x["role"]: x for x in r.json()["reports"]}[role]

    assert client.get(url).status_code == 200 and not writer.calls
    assert client.post(url, json={"role": "other"}).status_code == 422
    assert run("review")["message"] and not writer.calls
    assert run("market")["result"]["status"] == "ok"
    assert not run("market")["fresh"] and len(writer.calls) == 1
    assert run("financial")["result"]["status"] == "rejected"
    assert run("review")["message"] and len(writer.calls) == 2
    writer.reply = answer("F2")
    assert run("financial")["result"]["status"] == "ok"
    assert run("review")["result"]["status"] == "rejected"
    writer.reply = answer("F1", "F2")
    assert run("review")["result"]["status"] == "ok"
    assert "specialist interpretations" in writer.calls[-1]
    assert all("Private position" not in call for call in writer.calls)
    assert not run("review")["fresh"]
    assert db.scalar(select(func.count(Explanation.id))) == 5
    b = replace(b, facts=[replace(b.facts[0], value="102"), *b.facts[1:]])
    assert run("review")["message"] and len(writer.calls) == 5


def test_missing_provider_and_limit_do_not_send(empty_session, monkeypatch):
    b = sample_brief()
    assert panel(empty_session, b, None, Agent.MARKET)[1].message
    writer = FakeWriter(answer("F1"))
    monkeypatch.setattr("app.explain.service.DAILY_LIMIT", 0)
    reports = panel(empty_session, b, writer, Agent.MARKET)
    assert "limit" in reports[1].message and not writer.calls
