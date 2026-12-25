"""SQLite 접근 (SDD §6). 연결마다 foreign_keys를 켜야 ON DELETE CASCADE가 동작."""
import json
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS USER_PROFILE (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  values_json TEXT DEFAULT '[]',
  followup_enabled INTEGER DEFAULT 1,
  assistant_name TEXT DEFAULT '소절이',
  media_save_enabled INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS SESSION (
  id TEXT PRIMARY KEY,
  title TEXT,
  last_active_at TEXT,
  inputs TEXT DEFAULT '',
  status TEXT NOT NULL,
  started_at TEXT, ended_at TEXT,
  duration_sec INTEGER, turns INTEGER DEFAULT 0,
  risk_level TEXT
);
CREATE TABLE IF NOT EXISTS TURN (
  id INTEGER PRIMARY KEY,
  session_id TEXT NOT NULL REFERENCES SESSION(id) ON DELETE CASCADE,
  idx INTEGER, speaker TEXT, kind TEXT, text TEXT, media_path TEXT, created_at TEXT
);
CREATE TABLE IF NOT EXISTS ANALYSIS (
  id INTEGER PRIMARY KEY,
  session_id TEXT NOT NULL REFERENCES SESSION(id) ON DELETE CASCADE,
  round INTEGER, kept_at TEXT, title TEXT,
  facts_json TEXT, emotions_json TEXT,
  issue TEXT, goal TEXT, issue_key TEXT, expert_domain TEXT,
  emotion_mix_json TEXT,
  depression_score INTEGER, anxiety_score INTEGER, stress_score INTEGER,
  insomnia_score INTEGER, wellbeing_score INTEGER,
  function_decline INTEGER, uncertainty TEXT, dependency_level TEXT
);
CREATE TABLE IF NOT EXISTS OPTION (
  id INTEGER PRIMARY KEY,
  analysis_id INTEGER NOT NULL REFERENCES ANALYSIS(id) ON DELETE CASCADE,
  rank INTEGER, action TEXT, mindset TEXT, timing TEXT, reason TEXT,
  reversibility INTEGER, relationship INTEGER, long_term INTEGER,
  feasibility INTEGER, value_fit INTEGER,
  regret_score REAL, regret_risk TEXT
);
CREATE TABLE IF NOT EXISTS FOLLOWUP (
  id INTEGER PRIMARY KEY,
  session_id TEXT NOT NULL REFERENCES SESSION(id) ON DELETE CASCADE,
  scheduled_at TEXT, self_first INTEGER, status TEXT,
  executed_rank INTEGER, result TEXT, regret_level INTEGER, done_at TEXT
);
CREATE TABLE IF NOT EXISTS CRISIS_EVENT (
  id INTEGER PRIMARY KEY,
  session_id TEXT NOT NULL REFERENCES SESSION(id) ON DELETE CASCADE,
  turn_idx INTEGER, source TEXT, rule_ids TEXT, created_at TEXT
);
CREATE TABLE IF NOT EXISTS OPTION_FEEDBACK (
  analysis_id INTEGER NOT NULL REFERENCES ANALYSIS(id) ON DELETE CASCADE,
  rank INTEGER NOT NULL, vote TEXT, done_at TEXT, updated_at TEXT,
  PRIMARY KEY (analysis_id, rank)
);
CREATE TABLE IF NOT EXISTS MEMORY_FACT (
  id INTEGER PRIMARY KEY,
  session_id TEXT NOT NULL REFERENCES SESSION(id) ON DELETE CASCADE,
  text TEXT NOT NULL, sensitive INTEGER DEFAULT 0, created_at TEXT
);
CREATE TABLE IF NOT EXISTS PLAN (  -- 사용자가 말한 앞날의 일 (FR-AUTO-01). 지난 다음 날 한 번만 물음
  id INTEGER PRIMARY KEY,
  session_id TEXT NOT NULL REFERENCES SESSION(id) ON DELETE CASCADE,
  what TEXT NOT NULL, day TEXT NOT NULL,  -- KST 날짜
  asked_on TEXT,
  UNIQUE (what, day)
);
CREATE TABLE IF NOT EXISTS DEP_SIGNAL (  -- 의존 신호: 마무리 처리 한 번(방문)마다 한 줄. 원문 없이 횟수와 고민 주제만
  session_id TEXT NOT NULL REFERENCES SESSION(id) ON DELETE CASCADE,
  from_idx INTEGER NOT NULL,  -- 이 방문의 첫 말 번호. 실패 뒤 다시 처리하면 같은 줄을 덮어씀
  at TEXT, reliance INTEGER DEFAULT 0, delegate INTEGER DEFAULT 0, worry_topic TEXT,
  PRIMARY KEY (session_id, from_idx)
);
CREATE TABLE IF NOT EXISTS WORK_NOTE (
  day TEXT PRIMARY KEY,  -- KST 날짜, 하루 1개 (FR-AUTO-03)
  title TEXT, line TEXT, created_at TEXT
);
CREATE INDEX IF NOT EXISTS ix_session_active ON SESSION(last_active_at);
CREATE INDEX IF NOT EXISTS ix_analysis_round ON ANALYSIS(session_id, round);
CREATE INDEX IF NOT EXISTS ix_analysis_issue ON ANALYSIS(issue_key);
CREATE INDEX IF NOT EXISTS ix_followup ON FOLLOWUP(status, scheduled_at);
INSERT OR IGNORE INTO USER_PROFILE (id) VALUES (1);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


class DB:
    def __init__(self, path: str | Path = ":memory:"):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        # 파일 DB는 스레드마다 연결을 따로 씀: 화면 처리와 뒤에서 도는 대화 마무리·작업 노트가 한 연결을
        # 동시에 쓰면 읽기가 빈 결과로 끝나는 일이 있었음 (v0.18.0). 메모리 DB는 연결마다 따로라 하나를 나눠 씀
        self._path, self._local = str(path), threading.local()
        self._shared = self._connect() if path == ":memory:" else None
        self.con.executescript(SCHEMA)
        self._migrate()

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(self._path, check_same_thread=False, timeout=10)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys = ON")
        return con

    @property
    def con(self) -> sqlite3.Connection:
        if self._shared is not None:
            return self._shared
        c = getattr(self._local, "c", None)
        if c is None:
            c = self._local.c = self._connect()
        return c

    def _migrate(self) -> None:
        """나중에 추가한 열을 기존 DB에도 붙여 줌."""
        adds = [("SESSION", "opened_at", "TEXT"), ("SESSION", "title_custom", "INTEGER DEFAULT 0"),
                ("USER_PROFILE", "custom_values_json", "TEXT DEFAULT '[]'"),
                ("USER_PROFILE", "user_title", "TEXT DEFAULT '사용자님'"),  # v0.6.0: 소절이가 사용자를 부르는 호칭
                ("USER_PROFILE", "dev_pw", "TEXT"),  # v0.6.0: 개발자 콘솔 비밀번호 해시, NULL이면 초기값
                ("ANALYSIS", "emotion_notes_json", "TEXT DEFAULT '{}'"),  # v0.6.0: 감정별 한 줄 설명
                # v0.7.0: 대화 해석 요약, 추천을 만든 프롬프트 버전(만족도 비교), 위기 종류·오판 신고, 말투·원문 보관 기간
                ("ANALYSIS", "summary", "TEXT DEFAULT ''"), ("ANALYSIS", "prompt_ver", "TEXT"),
                ("CRISIS_EVENT", "kind", "TEXT"), ("CRISIS_EVENT", "reported_at", "TEXT"),
                ("USER_PROFILE", "tone", "TEXT DEFAULT 'default'"), ("USER_PROFILE", "tone_offered", "INTEGER DEFAULT 0"),
                ("USER_PROFILE", "tone_enabled", "INTEGER DEFAULT 0"),
                ("USER_PROFILE", "retention_days", "INTEGER DEFAULT 0"),
                ("SESSION", "crisis_score", "REAL DEFAULT 0"),  # v0.9.0: 위기 누적 점수
                # v0.12.0 기억: 기억 사용 여부, 기억 화면에서 지운 지난 대화, 해 보기로 한 추천을 물어본 시각
                ("USER_PROFILE", "memory_enabled", "INTEGER DEFAULT 1"), ("ANALYSIS", "forgotten", "INTEGER DEFAULT 0"),
                ("OPTION_FEEDBACK", "asked_at", "TEXT"),
                # v0.13.0 관계 단계(처음 만남·익숙함·신뢰)와 마지막으로 내린 시각 (FR-CMP-04)
                ("USER_PROFILE", "relationship_stage", "TEXT DEFAULT 'first'"), ("USER_PROFILE", "stage_at", "TEXT"),
                ("USER_PROFILE", "greeted_on", "TEXT"), ("USER_PROFILE", "greet_open", "INTEGER DEFAULT 0"),  # 그날 건넨 말에 아직 답이 없는지
                # v0.18.0 대화 마무리 처리 (FR-CONV-02, SDD §6): 처리 시각, 한 줄 요약, 이어짐
                ("SESSION", "closed_at", "TEXT"), ("SESSION", "summary", "TEXT DEFAULT ''"),
                ("SESSION", "continued", "INTEGER DEFAULT 0"),
                # v0.19.1: 마무리 처리한 마지막 말 번호(다음에는 그 뒤만 읽음), 건강 이야기가 있었는지(먼저 꺼내지 않음)
                # 사용자가 기억을 지운 때의 마지막 말 번호(그때까지 한 말은 기억으로 만들지 않음)
                ("SESSION", "closed_idx", "INTEGER"), ("SESSION", "health", "INTEGER DEFAULT 0"), ("SESSION", "forgot_idx", "INTEGER"),
                # 의존 수준을 추천 분석(ANALYSIS)이 아니라 사용자 상태로 (FR-SAFE-06). 신호는 횟수만, 원문 없음
                ("USER_PROFILE", "dependency_level", "TEXT"), ("USER_PROFILE", "dependency_at", "TEXT"),
                ("USER_PROFILE", "dep_signals", "TEXT DEFAULT '{}'"),
                ("USER_PROFILE", "proactive", "TEXT DEFAULT 'some'"),
                ("TURN", "chip", "TEXT")]  # 사용자가 누른 칩 종류 (개발자 콘솔 칩 사용 집계, FR-DEV-02)  # 먼저 꺼내기 빈도 (FR-AUTO-05)
        with self.con:
            self.con.execute("BEGIN IMMEDIATE")  # 중간에 멈추면 열 추가까지 되돌려, 다음 실행에서 처음부터 다시 옮김
            cols = {t: {r[1] for r in self.con.execute(f"PRAGMA table_info({t})")}  # 잠근 뒤에 읽음: 동시에 연 다른 앱이 이미 옮겼을 수 있음
                    for t in ("SESSION", "USER_PROFILE", "ANALYSIS", "CRISIS_EVENT", "OPTION_FEEDBACK", "TURN")}
            for t, c, typ in adds:
                if c not in cols[t]:
                    self.con.execute(f"ALTER TABLE {t} ADD COLUMN {c} {typ}")
            self.con.execute("UPDATE SESSION SET opened_at = COALESCE(opened_at, last_active_at)")
            # 이름 기본값이 달랐던 옛 DB: 사용자가 바꾼 적 없는(옛 기본값 그대로인) 이름만 소절이로
            self.con.execute("UPDATE USER_PROFILE SET assistant_name = '소절이' WHERE quote(assistant_name) = "
                             "(SELECT dflt_value FROM pragma_table_info('USER_PROFILE') WHERE name = 'assistant_name')")
            if "forgot_idx" not in cols["SESSION"]:  # 옛 버전에서 지운 대화: 아직 마무리 안 된 말을 다시 읽어 되살리지 않음
                self.con.execute("UPDATE SESSION SET forgot_idx = (SELECT MAX(idx) FROM TURN WHERE session_id = SESSION.id)"
                                 " WHERE id IN (SELECT session_id FROM ANALYSIS WHERE forgotten = 1)")
            if "reliance" in cols["SESSION"] and "closed_idx" not in cols["SESSION"]:
                # v0.18.0~v0.19.0 DB: SESSION 열에 있던 의존 신호를 옮김 (업데이트했다고 의존 보호가 풀리지 않게)
                self.con.execute("INSERT OR IGNORE INTO DEP_SIGNAL (session_id, from_idx, at, reliance, delegate, worry_topic)"
                                 " SELECT id, 0, last_active_at, reliance, delegate, worry_topic FROM SESSION")
                self.con.execute("UPDATE SESSION SET closed_idx = (SELECT MAX(idx) FROM TURN WHERE session_id = SESSION.id)"
                                 " WHERE closed_at IS NOT NULL")
                self.con.execute("UPDATE SESSION SET health = 1 WHERE id IN (SELECT session_id FROM MEMORY_FACT WHERE sensitive = 1)")

    def create_session(self) -> str:
        sid = str(uuid.uuid4())
        t = now()
        with self.con:
            self.con.execute(
                "INSERT INTO SESSION (id, status, started_at, last_active_at, opened_at) VALUES (?, 'ACTIVE', ?, ?, ?)",
                (sid, t, t, t),
            )
        return sid

    def session(self, sid: str) -> sqlite3.Row | None:
        return self.con.execute("SELECT * FROM SESSION WHERE id = ?", (sid,)).fetchone()

    def add_turn(self, sid: str, speaker: str, kind: str, text: str, media_path: str | None = None) -> int:
        with self.con:
            # 원문 보관 기간 삭제 뒤에도 번호가 되돌아가지 않게, 이미 처리한 번호까지 봄 (위기 재검사와 마무리 처리가 번호로 거름)
            idx = self.con.execute(
                "SELECT MAX(n) + 1 FROM (SELECT -1 AS n UNION ALL SELECT idx FROM TURN WHERE session_id = :s"
                " UNION ALL SELECT turn_idx FROM CRISIS_EVENT WHERE session_id = :s UNION ALL SELECT closed_idx FROM SESSION WHERE id = :s"
                " UNION ALL SELECT forgot_idx FROM SESSION WHERE id = :s)",
                {"s": sid}).fetchone()[0]
            t = now()
            self.con.execute(
                "INSERT INTO TURN (session_id, idx, speaker, kind, text, media_path, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (sid, idx, speaker, kind, text, media_path, t),
            )
            if speaker == "user":
                inputs = set(filter(None, (self.session(sid)["inputs"] or "").split(","))) | {kind}
                self.con.execute(
                    # 마무리 처리한 대화를 다시 열어 이어 말하면 다시 처리 대상 (closed_at 비움, FR-CONV-02)
                    "UPDATE SESSION SET turns = turns + 1, inputs = ?, last_active_at = ?, closed_at = NULL,"
                    " title = COALESCE(title, ?) WHERE id = ?",
                    # shortcut: 주제명은 2차 반복의 구조화(LLM) 전까지 첫 발화 앞 20자
                    (",".join(sorted(inputs)), t, text[:20], sid),
                )
        return idx

    def turns(self, sid: str) -> list[sqlite3.Row]:
        return self.con.execute("SELECT * FROM TURN WHERE session_id = ? ORDER BY idx", (sid,)).fetchall()

    def set_status(self, sid: str, status: str, risk_level: str | None = None) -> None:
        with self.con:
            self.con.execute(
                "UPDATE SESSION SET status = ?, risk_level = COALESCE(?, risk_level), last_active_at = ? WHERE id = ?",
                (status, risk_level, now(), sid),
            )

    def add_crisis_event(self, sid: str, turn_idx: int | None, source: str, rule_ids: list[str],
                         kind: str | None = None) -> None:
        with self.con:
            self.con.execute(
                "INSERT INTO CRISIS_EVENT (session_id, turn_idx, source, rule_ids, created_at, kind)"
                " VALUES (?, ?, ?, ?, ?, ?)", (sid, turn_idx, source, ",".join(rule_ids), now(), kind))

    def report_false_alarm(self, sid: str) -> bool:
        """사용자가 '위기 안내가 잘못 떴어요'를 누름 → 그 대화의 마지막 위기 기록에 표시 (판정은 되돌리지 않음)."""
        with self.con:
            n = self.con.execute(
                "UPDATE CRISIS_EVENT SET reported_at = ? WHERE id = (SELECT MAX(id) FROM CRISIS_EVENT"
                " WHERE session_id = ?) AND reported_at IS NULL", (now(), sid)).rowcount
        return n > 0

    # 열어본 시각과 마지막 대화 시각 중 늦은 쪽 (대화한 것도 열어본 것으로 봄). {d}는 정렬 방향
    SORTS = {"opened": "MAX(COALESCE(opened_at, ''), COALESCE(last_active_at, '')) {d}, rowid {d}",
             "created": "started_at {d}, rowid {d}", "name": "COALESCE(title, '') COLLATE NOCASE {d}, started_at DESC"}
    DEFAULT_DESC = {"opened": True, "created": True, "name": False}

    def list_sessions(self, sort: str = "opened", desc: bool | None = None) -> list[tuple]:
        """(id, title, 날짜, status). sort: opened(최근 순), created(생성일 순), name(이름 순).
        desc를 안 주면 기본 방향 (최근 순·생성일 순은 내림차순, 이름 순은 오름차순)."""
        d = "DESC" if (self.DEFAULT_DESC[sort] if desc is None else desc) else "ASC"
        rows = self.con.execute(
            "SELECT id, title, COALESCE(last_active_at, started_at), status FROM SESSION ORDER BY "
            + self.SORTS[sort].format(d=d)).fetchall()
        return [tuple(r) for r in rows]

    def touch_opened(self, sid: str) -> None:
        with self.con:
            self.con.execute("UPDATE SESSION SET opened_at = ? WHERE id = ?", (now(), sid))

    def rename_session(self, sid: str, title: str) -> None:
        """사용자가 바꾼 이름은 이후 분석이 덮어쓰지 않음."""
        with self.con:
            self.con.execute("UPDATE SESSION SET title = ?, title_custom = 1 WHERE id = ?", (title, sid))

    def delete_all_sessions(self) -> list[str]:
        ids = [r[0] for r in self.con.execute("SELECT id FROM SESSION")]
        with self.con:
            self.con.execute("DELETE FROM SESSION")
        return ids

    # --- 설정 (USER_PROFILE) ---
    def profile(self) -> dict:
        r = dict(self.con.execute("SELECT * FROM USER_PROFILE WHERE id = 1").fetchone())
        r["values"] = json.loads(r.pop("values_json") or "[]")
        r["custom_values"] = json.loads(r.pop("custom_values_json") or "[]")
        return r

    def set_profile(self, **kw) -> None:
        if "values" in kw:
            kw["values_json"] = json.dumps(kw.pop("values"), ensure_ascii=False)
        if "custom_values" in kw:
            kw["custom_values_json"] = json.dumps(kw.pop("custom_values"), ensure_ascii=False)
        with self.con:
            for k, v in kw.items():
                assert k in {"values_json", "followup_enabled", "assistant_name", "media_save_enabled",
                             "custom_values_json", "user_title", "dev_pw", "tone", "tone_offered", "tone_enabled",
                             "retention_days", "memory_enabled", "relationship_stage", "stage_at", "greeted_on", "greet_open",
                             "dependency_level", "dependency_at", "dep_signals", "proactive"}, k
                self.con.execute(f"UPDATE USER_PROFILE SET {k} = ? WHERE id = 1", (v,))

    # --- 세션 종료·분석 ---
    def end_session(self, sid: str) -> None:
        s = self.session(sid)
        t = now()
        dur = int((datetime.fromisoformat(t) - datetime.fromisoformat(s["started_at"])).total_seconds())
        with self.con:
            self.con.execute("UPDATE SESSION SET ended_at = ?, duration_sec = ? WHERE id = ?", (t, dur, sid))

    def save_analysis(self, sid: str, st, ranked: list, uncertainty: str, dependency_level: str | None,
                      risk_level: str, prompt_ver: str | None = None) -> int:
        with self.con:
            rnd = self.con.execute("SELECT COALESCE(MAX(round), 0) + 1 FROM ANALYSIS WHERE session_id = ?",
                                   (sid,)).fetchone()[0]
            aid = self.con.execute(
                "INSERT INTO ANALYSIS (session_id, round, title, facts_json, emotions_json, issue, goal, issue_key,"
                " expert_domain, emotion_mix_json, depression_score, anxiety_score, stress_score, insomnia_score,"
                " wellbeing_score, function_decline, uncertainty, dependency_level, emotion_notes_json, summary, prompt_ver)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (sid, rnd, st.title, json.dumps(st.facts, ensure_ascii=False), json.dumps(st.emotions, ensure_ascii=False),
                 st.issue, st.goal, st.issue_key, st.expert_domain, json.dumps(st.mix, ensure_ascii=False),
                 st.depression_score, st.anxiety_score, st.stress_score, st.insomnia_score, st.wellbeing_score,
                 int(st.function_decline), uncertainty, dependency_level, json.dumps(st.notes, ensure_ascii=False),
                 st.summary, prompt_ver)).lastrowid
            self.con.executemany(
                "INSERT INTO OPTION (analysis_id, rank, action, mindset, timing, reason, reversibility, relationship,"
                " long_term, feasibility, value_fit, regret_score, regret_risk) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [(aid, o.rank, o.action, o.mindset, o.timing, o.reason, o.axes.reversibility, o.axes.relationship,
                  o.axes.long_term, o.axes.feasibility, o.axes.value_fit, o.regret_score, o.regret_risk) for o in ranked])
            self.con.execute("UPDATE SESSION SET title = CASE WHEN title_custom = 1 THEN title ELSE ? END,"
                             " status = 'DONE', risk_level = ?, last_active_at = ? WHERE id = ?",
                             (st.title, risk_level, now(), sid))
        return aid

    def last_analysis(self, sid: str, rnd: int | None = None):
        """rnd를 주면 그 회차, 없으면 마지막 회차."""
        a = self.con.execute("SELECT * FROM ANALYSIS WHERE session_id = ? AND (? IS NULL OR round = ?)"
                             " ORDER BY round DESC LIMIT 1", (sid, rnd, rnd)).fetchone()
        if a is None:
            return None, []
        opts = self.con.execute("SELECT * FROM OPTION WHERE analysis_id = ? ORDER BY rank", (a["id"],)).fetchall()
        return a, opts

    def score_history(self, limit: int = 50) -> list[dict]:
        """상담 수준·추이용 분석 기록 (세션별 마지막 회차, 오래된 것부터)."""
        rows = self.con.execute(
            "SELECT s.ended_at AS at, a.* FROM ANALYSIS a JOIN SESSION s ON s.id = a.session_id"
            " WHERE a.round = (SELECT MAX(round) FROM ANALYSIS b WHERE b.session_id = a.session_id)"
            " ORDER BY s.ended_at DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in reversed(rows)]

    def delete_session(self, sid: str) -> None:
        with self.con:
            self.con.execute("DELETE FROM SESSION WHERE id = ?", (sid,))

    # --- 추천 피드백·실행 체크 ---
    def set_feedback(self, aid: int, rank: int, vote: str | None = None, done: bool | None = None) -> dict:
        """vote: up·down·None(취소), done: 해봤어요 표시. 넘기지 않은 값은 그대로 둠."""
        t = now()
        with self.con:
            self.con.execute("INSERT OR IGNORE INTO OPTION_FEEDBACK (analysis_id, rank, updated_at) VALUES (?, ?, ?)",
                             (aid, rank, t))
            if vote is not None:
                self.con.execute("UPDATE OPTION_FEEDBACK SET vote = NULLIF(?, ''), updated_at = ?"
                                 " WHERE analysis_id = ? AND rank = ?", (vote, t, aid, rank))
            if done is not None:
                self.con.execute("UPDATE OPTION_FEEDBACK SET done_at = ?, updated_at = ? WHERE analysis_id = ? AND rank = ?",
                                 (t if done else None, t, aid, rank))
        return self.feedback(aid).get(rank, {})

    def feedback(self, aid: int) -> dict[int, dict]:
        return {r["rank"]: {"vote": r["vote"], "done": bool(r["done_at"])} for r in self.con.execute(
            "SELECT rank, vote, done_at FROM OPTION_FEEDBACK WHERE analysis_id = ?", (aid,))}

    def purge_turns(self, days: int, cutoff_iso: str) -> list[str]:
        """원문 보관 기간이 지난 대화의 말(TURN)만 지움. 분석 결과·추이는 남김. 지운 대화 ID 목록."""
        if days <= 0:
            return []
        ids = [r[0] for r in self.con.execute(
            "SELECT DISTINCT s.id FROM SESSION s JOIN TURN t ON t.session_id = s.id WHERE s.last_active_at < ?",
            (cutoff_iso,))]
        with self.con:
            self.con.executemany("DELETE FROM TURN WHERE session_id = ?", [(i,) for i in ids])
        return ids

    def export(self) -> dict:
        """내 데이터 내보내기: 모든 표를 그대로. 개발자 콘솔 비밀번호 해시는 뺌."""
        out = {}
        for t in ("USER_PROFILE", "SESSION", "TURN", "ANALYSIS", "OPTION", "OPTION_FEEDBACK", "FOLLOWUP", "CRISIS_EVENT",
                  "MEMORY_FACT", "PLAN", "DEP_SIGNAL"):
            out[t] = [dict(r) for r in self.con.execute(f"SELECT * FROM {t}")]
        for r in out["USER_PROFILE"]:
            r.pop("dev_pw", None)
        return out
