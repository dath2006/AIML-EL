"""Auditor decisions, stored in SQLite (one file, no server). Swap for PostgreSQL by changing connect()."""
from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DB = Path(os.environ.get("TOLLGUARD_DB", Path(__file__).resolve().parents[1] / "reviews.sqlite3"))

OUTCOMES = {
    "open": "Not reviewed yet",
    "in_review": "Being reviewed",
    "confirmed_discrepancy": "Confirmed discrepancy",
    "legitimate_exception": "Legitimate exception",
    "data_quality": "Data-quality issue",
    "inconclusive": "Inconclusive",
}

SCHEMA = """
create table if not exists reviews (
  plaza_id text not null,
  month text not null,              -- YYYY-MM
  outcome text not null,
  note text not null default '',
  confirmed_loss_rs real,           -- only when outcome = confirmed_discrepancy
  explained_rs real,                -- amount the auditor could explain (timing, exemption, outage...)
  reviewer text not null default '',
  updated_at text not null,
  primary key (plaza_id, month)
);
"""


def connect() -> sqlite3.Connection:
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    con.execute(SCHEMA)
    return con


def get(plaza_id: str, month: str) -> dict | None:
    with connect() as con:
        row = con.execute("select * from reviews where plaza_id=? and month=?", (plaza_id, month)).fetchone()
    return dict(row) if row else None


def put(plaza_id: str, month: str, data: dict) -> dict:
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with connect() as con:
        con.execute(
            """insert into reviews (plaza_id, month, outcome, note, confirmed_loss_rs, explained_rs, reviewer, updated_at)
               values (?,?,?,?,?,?,?,?)
               on conflict(plaza_id, month) do update set outcome=excluded.outcome, note=excluded.note,
                 confirmed_loss_rs=excluded.confirmed_loss_rs, explained_rs=excluded.explained_rs,
                 reviewer=excluded.reviewer, updated_at=excluded.updated_at""",
            (plaza_id, month, data["outcome"], data.get("note") or "", data.get("confirmed_loss_rs"),
             data.get("explained_rs"), data.get("reviewer") or "", now))
    return get(plaza_id, month)


def all_reviews() -> list[dict]:
    with connect() as con:
        return [dict(r) for r in con.execute("select * from reviews order by updated_at desc")]
