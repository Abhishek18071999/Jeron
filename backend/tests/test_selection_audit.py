import json

import pytest

from app.backtest.selection_audit import cohort, split_scores


def test_stable_winner_and_rank_reversal():
    below, tied, skipped, wins = split_scores({"A": [1] * 4, "B": [0] * 4}, 4)
    assert (below, tied, skipped, wins["A"]) == (0, 0, 0, 6)
    below, tied, skipped, wins = split_scores({"A": [1, 1, -1, -1], "B": [0] * 4}, 4)
    assert (below, tied, skipped, wins.total()) == (2, 0, 4, 2)


def test_matched_archive_excludes_holdout_and_rejects_gaps(tmp_path):
    runs = [
        dict(
            id=k,
            strategy_version=k,
            holdout_start="2025-01-03",
            oos_start="2025-01-01",
            fingerprint="same",
        )
        for k in ("A", "B")
    ]
    curves = [
        dict(
            id=k,
            strategy_version=k,
            equity=[
                dict(date="2025-01-01", equity=100),
                dict(date="2025-01-02", equity=105),
                dict(date="2025-01-03", equity=None),
            ],
        )
        for k in ("A", "B")
    ]
    (tmp_path / "runs.json").write_text(json.dumps(runs))
    path = tmp_path / "equity.json"
    path.write_text(json.dumps(curves))
    assert len(cohort(tmp_path, "same")["A"]) == 1
    curves[0]["equity"].pop(1)
    path.write_text(json.dumps(curves))
    with pytest.raises(ValueError, match="identical"):
        cohort(tmp_path, "same")
