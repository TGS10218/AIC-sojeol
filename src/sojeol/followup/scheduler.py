"""사후 점검 예약·조회·기록·취소 (Model Spec §4-2, SDD §3-5)."""
from datetime import datetime, timedelta

from sojeol.store.db import DB

DAYS = {"low": [7], "mid": [3, 7], "high": [3, 7]}


def plan(db: DB, session_id: str, level: str, now: datetime, demo_now: bool = False) -> int:
    rows = [(session_id, (now if demo_now else now + timedelta(days=d)).isoformat(), int(level == "high"))
            for d in DAYS[level]]
    with db.con:
        db.con.executemany(
            "INSERT INTO FOLLOWUP (session_id, scheduled_at, self_first, status) VALUES (?, ?, ?, 'pending')", rows)
    return len(rows)


def due(db: DB, now: datetime, expire_days: int = 3) -> list:
    """예약 시각이 지났고 3일 이내인 pending 점검. 3일이 넘은 것은 만료 처리."""
    cutoff = (now - timedelta(days=expire_days)).isoformat()
    with db.con:
        db.con.execute("UPDATE FOLLOWUP SET status = 'expired' WHERE status = 'pending' AND scheduled_at < ?", (cutoff,))
    return db.con.execute(
        "SELECT * FROM FOLLOWUP WHERE status = 'pending' AND scheduled_at <= ? ORDER BY scheduled_at",
        (now.isoformat(),)).fetchall()


def record(db: DB, fid: int, executed_rank: int | None, result: str, regret: int, now: datetime) -> None:
    with db.con:
        db.con.execute(
            "UPDATE FOLLOWUP SET status = 'done', executed_rank = ?, result = ?, regret_level = ?, done_at = ? WHERE id = ?",
            (executed_rank, result, regret, now.isoformat(), fid))


def cancel_all(db: DB) -> None:
    with db.con:
        db.con.execute("UPDATE FOLLOWUP SET status = 'cancelled' WHERE status = 'pending'")
