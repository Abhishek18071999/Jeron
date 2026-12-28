from dataclasses import replace
from datetime import date

from app.explain.agents import Agent, scoped
from app.explain.facts import Fact, Kind, build_brief
from app.explain.narrate import user_prompt
from tests.test_explain import _inputs


def test_specialists_cannot_see_positions_signals_or_private_notes():
    b = build_brief(_inputs(holding=(77, 33, 12)))
    b = replace(b, unknowns=["private note"])
    assert any(f.topic == "holding" for f in b.facts)
    seen = set()
    for role in Agent:
        selected = scoped(b, role)
        assert not selected.unknowns
        assert "private note" not in user_prompt(selected, None)
        for f in selected.facts:
            assert f.topic not in ("holding", "signal")
            assert f.id not in seen
            seen.add(f.id)
    assert seen


def sample_brief():
    b = build_brief(_inputs())
    return replace(
        b,
        facts=[
            Fact("F1", "price", "Close", "100", Kind.DATA, "NSE", date(2025, 1, 1)),
            Fact("F2", "fundamentals", "Margin", "20%", Kind.CALCULATED, "NSE", date(2025, 1, 1)),
            Fact("F3", "holding", "Private position", "99", Kind.DATA, "journal", date(2025, 1, 1)),
        ],
    )


def test_ownership_uses_india_cutoff_and_distinguishes_encumbrances(monkeypatch):
    from datetime import datetime, timedelta
    from decimal import Decimal

    from app.explain.agents import add_ownership
    from app.shareholding.history import Holding, trend
    from app.signals.build import IST

    b = sample_brief()
    stamp = datetime.combine(b.as_of, datetime.min.time(), tzinfo=IST)

    def load(session, symbol, before):
        assert before == stamp + timedelta(days=1)
        return trend(
            [
                Holding(
                    symbol,
                    date(2025, 12, 31),
                    stamp,
                    False,
                    Decimal("50"),
                    promoter_shares=1000,
                    encumbered_shares=100,
                )
            ]
        )

    monkeypatch.setattr("app.explain.agents.stock_trend", load)
    owned = scoped(add_ownership(None, b), Agent.OWNERSHIP)
    assert len(owned.facts) == 2 and owned.facts[1].value == "10.00%"
    assert "encumbered" in owned.facts[1].label
    assert owned.facts[0].as_of == b.as_of


def test_interactive_gemini_stops_after_one_timeout():
    import httpx
    import pytest

    from app.explain.agents import panel
    from app.explain.writers import ChatWriter
    from app.news.deepseek import LabellerError
    from app.news.gemini import GeminiLabeller

    calls = []

    def timeout(request):
        calls.append(request)
        raise httpx.ReadTimeout("simulated timeout")

    with httpx.Client(transport=httpx.MockTransport(timeout)) as client:
        lab = GeminiLabeller("fake", client=client, sleep=lambda _: pytest.fail("unexpected retry"))
        writer = ChatWriter(lab)
        panel(None, replace(sample_brief(), facts=[]), writer, None)
        with pytest.raises(LabellerError, match="simulated timeout"):
            writer.write("system", "user")
        assert len(calls) == 1
