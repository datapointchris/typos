from __future__ import annotations

import datetime as dt
from pathlib import Path
from unittest.mock import Mock

import pytest

from typos import cached_session_totals
from typos.analyzer import TypingTotals
from typos.cached_session_totals import totals_between
from typos.storage import append_event


def test_a_file_is_parsed_again_only_when_its_content_changes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('TYPOS_DATA_DIR', str(tmp_path / 'data'))
    monkeypatch.setenv('XDG_CACHE_HOME', str(tmp_path / 'cache'))
    reconstruct = Mock(wraps=cached_session_totals.reconstruct)
    monkeypatch.setattr(cached_session_totals, 'reconstruct', reconstruct)
    session = tmp_path / 'data' / 'sessions' / '2026-04-26.jsonl'
    days = dt.date(2026, 4, 1), dt.date(2026, 5, 1)
    second = 1_000_000_000
    for at in (1, 2):
        append_event({'ts_ns': at * second, 'key': 'a', 'mode': 'i'}, session)

    assert [totals_between(*days), totals_between(*days)] == [TypingTotals(chars=2, active_ns=second)] * 2
    assert reconstruct.call_count == 1

    append_event({'ts_ns': 3 * second, 'key': 'a', 'mode': 'i'}, session)
    assert totals_between(*days) == TypingTotals(chars=3, active_ns=2 * second)
    assert reconstruct.call_count == 2
