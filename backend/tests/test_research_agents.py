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
