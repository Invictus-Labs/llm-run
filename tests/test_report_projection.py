"""Read the same reporting data from current and older dispatch tables."""

from contextlib import closing
import sqlite3

import pytest

from llm_run.ledger import Ledger, SCHEMA
from llm_run.report import collect


def test_collect_reads_only_report_fields(tmp_path, monkeypatch):
    path = tmp_path / "current.sqlite"
    with closing(sqlite3.connect(path)) as conn:
        conn.executescript(SCHEMA)
        conn.executemany(
            "INSERT INTO dispatch (ts, caller, tokens_in) VALUES (?, ?, 42)",
            [("2026-01-01", "old"), ("2026-01-02", "z"), ("2026-01-02", "a")],
        )
        conn.commit()

    before = path.read_bytes()
    columns = []
    original = Ledger.read_since

    def observe(*args, **kwargs):
        rows = original(*args, **kwargs)
        columns.extend(set(row) for row in rows)
        return rows

    monkeypatch.setattr(Ledger, "read_since", staticmethod(observe))
    hops = collect("2026-01-02", [path])
    assert [hop["caller"] for hop in hops] == ["z", "a"]
    assert columns == [set(hop) - {"source"} for hop in hops]
    assert original(path, "2026-01-02")[0]["tokens_in"] == 42
    assert path.read_bytes() == before


def test_collect_older_ledger_preserves_defaults(tmp_path):
    path = tmp_path / "legacy.sqlite"
    with closing(sqlite3.connect(path)) as conn:
        conn.executescript(
            "CREATE TABLE dispatch (id INTEGER PRIMARY KEY, ts TEXT, engine TEXT);"
            "INSERT INTO dispatch VALUES (1, '2026-01-02', 'local');"
        )
    assert collect("2026-01-02", [path]) == [{
        "ts": "2026-01-02", "engine": "local", "caller": "unknown", "lane": "-",
        "status": "-", "fallback_depth": 0, "exit_code": None, "source": str(path),
    }]


def test_collect_does_not_hide_database_errors(tmp_path):
    path = tmp_path / "invalid.sqlite"
    path.touch()
    with pytest.raises(sqlite3.OperationalError, match="no such table"):
        collect("2026-01-02", [path])
