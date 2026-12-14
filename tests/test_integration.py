"""IT-01, IT-04~09, IT-11, IT-13~15, UT-CORE-01~04, UT-VOICE-02 (TS §2~3). LLM·STT는 모의."""
from datetime import datetime, timezone

import numpy as np
import pytest
from PIL import Image

from sojeol import config
from sojeol.core.models import Choice, CrisisOut, MemoryFact, MemoryOut, OptionsOut, StructureOut, TurnReplyOut
from sojeol.core.session import SessionController
from sojeol.llm import client as llm
from sojeol.store.db import DB
from sojeol.voice import stt

CFG = config.load()
NOW = datetime(2026, 12, 9, 12, tzinfo=timezone.utc)

STRUCT = dict(facts=["3개월 전 200만 원 빌려줌"], emotions=["화남", "서운함"], title="친구에게 빌려준 돈",
              issue="모임에서 말할지 따로 연락할지", goal="관계를 지키며 돈 돌려받기", issue_key="친구_돈",
              expert_domain="money", emotion_mix=[{"emotion": "분노", "ratio": 0.6, "note": "약속을 어긴 친구에게 느낀 억울함이에요"}, {"emotion": "슬픔", "ratio": 0.4, "note": "믿었던 친구에게 서운해요"}], depression_score=20,
              anxiety_score=40, stress_score=55, insomnia_score=10, wellbeing_score=60, function_decline=False)
OPTIONS = {"options": [
    {"action": "오늘 따로 문자 보내기", "direction": "상대와 대화", "mindset": "차분히 선 긋는 마음", "timing": "오늘",
     "axes": {"reversibility": 5, "relationship": 4, "long_term": 4, "feasibility": 5, "value_fit": 4}, "reason": "모임 전에 둘이 먼저 정리돼요."},
    {"action": "모임에서 대놓고 말하기", "direction": "관점 바꾸기", "mindset": "단번에 끝내는 마음", "timing": "이번 주",
     "axes": {"reversibility": 1, "relationship": 1, "long_term": 2, "feasibility": 4, "value_fit": 2}, "reason": "다들 보는 앞이라 또 싸우게 되지 않을까요?"},
    {"action": "갚을 날짜 정해 달라고 하기", "direction": "기준·경계 세우기", "mindset": "약속을 받아 두는 마음", "timing": "이번 주",
     "axes": {"reversibility": 4, "relationship": 4, "long_term": 5, "feasibility": 4, "value_fit": 4}, "reason": "날짜가 있어야 미루지 못해요."}],
    "uncertainty": "친구 사정에 따라 달라질 수 있어요"}


class FakeLLM:
    def __init__(self, crisis=False, struct=None, fail_analyze=False, reply_kind="ask", caption=None, facts=(),
                 reply="그래서 어떻게 하고 싶으세요?", choices=()):
        self.crisis, self.struct, self.fail, self.kind, self.caption = crisis, struct or STRUCT, fail_analyze, reply_kind, caption
        self.reply = reply
        self.choices = list(choices)  # 턴 응답 칩: (kind, label) 목록
        self.facts = list(facts)  # 사용자 사실 뽑기(MemoryOut) 응답: (text, sensitive) 목록
        self.requests = []

    def __call__(self, system, messages, schema, model, **kw):
        self.requests.append((schema.__name__, messages))
        if schema is CrisisOut:
            text = str(messages)
            hit = self.crisis or "끝내고 싶" in text or "유서" in text
            judged = messages[0]["content"].split("판정할 글:\n")[-1]
            return CrisisOut(kind="suicide" if hit else "none", evidence=judged[:4] if hit else "", crisis=hit)
        if schema is TurnReplyOut:
            return TurnReplyOut(reply=self.reply, kind=self.kind,
                                goal="돈 돌려받기" if self.kind == "confirm_goal" else None, image_caption=self.caption,
                                choices=[Choice(kind=k, label=l) for k, l in self.choices])
        if schema is MemoryOut:
            return MemoryOut(facts=[MemoryFact(text=t, sensitive=s) for t, s in self.facts])
        if self.fail:
            raise llm.LLMError("down")
        if schema is StructureOut:
            return StructureOut(**self.struct)
        return OptionsOut(**OPTIONS)


@pytest.fixture
def make(monkeypatch):
    def _make(**kw):
        fake = FakeLLM(**kw)
        monkeypatch.setattr(llm, "complete_json", fake)
        db = DB()
        return SessionController(db, CFG), db, fake
    return _make


def talk(ctl, n=3):
    sid = ctl.start()
    for t in ["지훈이가 돈을 안 갚아요", "200만 원이에요", "모임에서 말할지 고민이에요"][:n]:
        ctl.handle_text(sid, t)
    return sid


def test_it_01_text_session_to_result(make):
    ctl, db, _ = make()
    sid = talk(ctl)
    r = ctl.end(sid, NOW)
    assert r.status == "DONE" and 3 <= len(r.output.options) <= 5
    assert [o.rank for o in r.output.options] == [1, 2, 3]
    assert r.output.options[0].action == "오늘 따로 문자 보내기" and r.output.options[-1].regret_risk == "high"
    assert r.output.situation["goal"] and r.output.evidence == "유사 사례 패턴 기준"
    assert db.con.execute("SELECT COUNT(*) FROM OPTION").fetchone()[0] == 3


def test_it_04_whole_context_recheck(make):
    ctl, db, fake = make()
    sid = talk(ctl, 2)
    fake.crisis = True  # 턴 단위로는 통과, 전체 맥락 재검사에서만 위기
    r = ctl.end(sid, NOW)
    assert r.status == "CRISIS" and db.con.execute("SELECT COUNT(*) FROM OPTION").fetchone()[0] == 0
    assert db.con.execute("SELECT turn_idx FROM CRISIS_EVENT").fetchone()[0] == 3  # 재검사한 마지막 턴


def test_it_05_mid_level_after_high_scores(make):
    ctl, db, _ = make(struct=dict(STRUCT, depression_score=70))
    for _ in range(3):
        r = ctl.end(talk(ctl, 1), NOW)
    assert r.output.risk_level == "mid"


def test_it_06_07_followup_on_off(make):
    ctl, db, _ = make()
    ctl.end(talk(ctl, 1), NOW)
    assert db.con.execute("SELECT COUNT(*) FROM FOLLOWUP WHERE status = 'pending'").fetchone()[0] >= 1
    db.set_profile(followup_enabled=0)
    sid = talk(ctl, 1)
    ctl.end(sid, NOW)
    assert db.con.execute("SELECT COUNT(*) FROM FOLLOWUP WHERE session_id = ?", (sid,)).fetchone()[0] == 0


def test_it_08_past_followup_in_prompt(make):
    from sojeol.followup import scheduler
    ctl, db, fake = make()
    ctl.end(talk(ctl, 1), NOW)
    fid = db.con.execute("SELECT id FROM FOLLOWUP LIMIT 1").fetchone()[0]
    scheduler.record(db, fid, 1, "문자 보냈고 답 받음", 2, NOW)
    ctl.end(talk(ctl, 1), NOW)
    last_options_req = [m for n, m in fake.requests if n == "OptionsOut"][-1]
    assert "후회 정도 2/5" in last_options_req[0]["content"]


def test_it_09_llm_down_failed(make):
    ctl, db, _ = make(fail_analyze=True)
    sid = talk(ctl, 2)
    r = ctl.end(sid, NOW)
    assert r.status == "FAILED" and db.session(sid)["status"] == "FAILED" and len(ctl.history(sid)) == 4


def test_it_10_no_raw_identifiers(make):
    ctl, db, fake = make()
    sid = ctl.start()
    ctl.handle_text(sid, "민수가 010-1234-5678로 전화했어요")
    assert "민수" not in str(fake.requests) and "1234-5678" not in str(fake.requests)
    assert all("민수" not in t for _, t in ctl.history(sid))


def test_it_11_crisis_reopen(make):
    ctl, db, _ = make()
    sid = ctl.start()
    ctl.handle_text(sid, "유서를 써 봤어요")
    assert ctl.reopen(sid).status == "CRISIS" and ctl.output(sid) is None


def test_it_13_confirm_goal(make):
    ctl, db, _ = make(reply_kind="confirm_goal")
    sid = ctl.start()
    r = ctl.handle_text(sid, "친구가 돈을 안 갚아요. 관계는 지키고 싶어요", chip="sort")  # 목표 확인은 고민 정리 갈래 안에서만
    assert r.reply_kind == "confirm_goal" and r.goal
    ctl.end(sid, NOW)
    assert db.con.execute("SELECT goal FROM ANALYSIS").fetchone()[0]


def test_it_14_crisis_in_photo_caption(make, tmp_path):
    ctl, db, _ = make(caption="'다 끝내고 싶다'라고 적힌 쪽지")
    sid = ctl.start()
    p = tmp_path / "note.png"
    Image.new("RGB", (100, 100)).save(p)
    r = ctl.handle_media(sid, str(p), consent=True)
    assert r.crisis and db.session(sid)["status"] == "CRISIS" and not p.exists()


def test_it_15_resume_and_reanalyze(make):
    ctl, db, _ = make()
    sid = talk(ctl, 2)
    ctl.end(sid, NOW)
    assert ctl.keep(sid, "resume") == "resume" and db.session(sid)["status"] == "ACTIVE"
    ctl.handle_text(sid, "근데 그 친구가 요즘 형편이 어렵대요")
    ctl.end(sid, NOW)
    rounds = db.con.execute("SELECT round, kept_at FROM ANALYSIS ORDER BY round").fetchall()
    assert [r[0] for r in rounds] == [1, 2] and rounds[0][1] is not None
    assert db.con.execute("SELECT COUNT(DISTINCT analysis_id) FROM OPTION").fetchone()[0] == 2
    assert ctl.reopen(sid).status == "DONE"


def test_ut_core_01_no_consent(make, tmp_path):
    ctl, db, fake = make()
    p = tmp_path / "a.png"
    Image.new("RGB", (10, 10)).save(p)
    assert ctl.handle_media(ctl.start(), str(p), consent=False) is None
    assert not p.exists() and fake.requests == []


def test_ut_core_02_only_captured_saved(make, tmp_path, monkeypatch):
    ctl, db, _ = make()
    ctl.save_dir = tmp_path / "media"
    db.set_profile(media_save_enabled=1)
    sid = ctl.start()
    for captured in (True, False):
        p = tmp_path / f"{captured}.png"
        Image.new("RGB", (10, 10)).save(p)
        ctl.handle_media(sid, str(p), consent=True, captured=captured)
    paths = [r["media_path"] for r in db.turns(sid) if r["speaker"] == "user"]
    assert paths[0] and paths[1] is None


def test_ut_core_03_list_sorted(make):
    ctl, db, _ = make()
    ids = [talk(ctl, 1) for _ in range(3)]
    listed = [s[0] for s in ctl.list_sessions()]
    assert listed == list(reversed(ids)) and all(s[1] for s in ctl.list_sessions())


def test_ut_core_04_keep_home(make):
    ctl, db, _ = make()
    sid = talk(ctl, 1)
    ctl.end(sid, NOW)
    assert ctl.keep(sid, "home") == "home" and db.session(sid)["status"] == "DONE"
    assert db.con.execute("SELECT kept_at FROM ANALYSIS").fetchone()[0]


def test_ut_voice_02_stt_failure_no_file(make, monkeypatch, tmp_path):
    ctl, db, _ = make()
    ctl.save_dir = tmp_path / "media"

    def boom(*a, **k):
        raise RuntimeError("stt")
    monkeypatch.setattr(stt, "transcribe", boom)
    text, msg = ctl.transcribe(ctl.start(), (16000, np.zeros(16000, np.int16)))
    assert text == "" and msg.startswith("잘 못 들었어요") and not (tmp_path / "media").exists()


# --- MVP 사용 피드백 수정 (2026-12-10) ---
def test_stt_unavailable_tells_user(make, monkeypatch):
    ctl, _, _ = make()

    def no_dll(*a, **k):
        raise stt.STTUnavailable("ctranslate2.dll")
    monkeypatch.setattr(stt, "transcribe", no_dll)
    text, msg = ctl.transcribe(ctl.start(), (48000, np.ones(48000, np.int16)))
    assert "음성 인식을 쓸 수 없어요" in msg


def test_int16_quiet_audio_is_scaled():
    x = stt.to_16k_mono(16000, np.full(100, 1, np.int16))  # 아주 작은 소리도 int16이면 나눔
    assert x.max() < 0.001


def test_end_without_user_turn_skips_llm(make):
    ctl, _, fake = make()
    assert ctl.end(ctl.start(), NOW).status == "EMPTY" and fake.requests == []


def test_emotion_mix_normalized():
    st = StructureOut(**{**STRUCT, "title": "가" * 30, "stress_score": 130,
                         "emotion_mix": [{"emotion": "분노", "ratio": 3, "note": "a"}, {"emotion": "슬픔", "ratio": 1, "note": "b"}]})
    assert st.mix == {"분노": 0.75, "슬픔": 0.25} and len(st.title) == 20 and st.stress_score == 100


def test_weak_keyword_needs_llm(make):
    ctl, db, _ = make()
    sid = ctl.start()
    r = ctl.handle_text(sid, "친구가 예전에 자해했었대요")  # weak 키워드, 모의 LLM은 위기 아님
    assert not r.crisis and db.session(sid)["status"] == "ACTIVE"


def test_resume_after_crisis_then_analyze(make):
    ctl, db, _ = make()
    sid = ctl.start()
    assert ctl.handle_text(sid, "자살하고 싶어요").crisis
    ctl.resume_after_crisis(sid)
    assert db.session(sid)["status"] == "ACTIVE" and db.session(sid)["risk_level"] == "high"
    ctl.handle_text(sid, "지훈이가 돈을 안 갚아요")
    steps = []
    r = ctl.end(sid, NOW, steps.append)  # 복귀 전 발화는 다시 위기로 잡지 않음
    assert r.status == "DONE" and steps[0] == "위기 신호 다시 확인" and len(steps) == 3


def test_logs_routed_by_area_and_nature(tmp_path):
    import logging
    from sojeol import logs
    h = logs.DailyRouter(tmp_path)
    for name, lvl in (("sojeol.voice.stt", logging.WARNING), ("sojeol.llm.client", logging.ERROR), ("httpx", logging.INFO)):
        h.handle(logging.LogRecord(name, lvl, __file__, 1, "x", None, None))
    day = next(tmp_path.iterdir())
    assert day.name.startswith("log_") and sorted(p.name for p in day.iterdir()) == [
        "external_info.log", "llm_error.log", "voice_warning.log"]
    assert "[음성인식]" in (day / "voice_warning.log").read_text(encoding="utf-8")


# --- MVP v0.3.0 ---
def test_llm_schemas_have_no_empty_objects():
    """구조화 출력은 객체에 additionalProperties: false를 강제함. dict 필드는 늘 {}가 되므로 금지."""
    from anthropic.lib._parse._transform import transform_schema
    from sojeol.core.models import OptionsOut

    def walk(n):
        if isinstance(n, dict):
            assert not (n.get("type") == "object" and not n.get("properties")), n
            for v in n.values():
                walk(v)
        elif isinstance(n, list):
            for v in n:
                walk(v)
    for m in (StructureOut, OptionsOut, TurnReplyOut, CrisisOut):
        walk(transform_schema(m.model_json_schema()))


def test_session_list_sort_rename_delete(make, tmp_path):
    ctl, db, _ = make()
    ctl.save_dir = tmp_path
    a, b = talk(ctl, 1), talk(ctl, 1)
    ctl.open(a)
    db.con.execute("UPDATE SESSION SET opened_at = ? WHERE id = ?", ("2999-01-01", a))  # 같은 시각 충돌 방지
    assert ctl.list_sessions("opened")[0][0] == a and ctl.list_sessions("created")[0][0] == b
    ctl.rename(b, "가나다 고민")
    ctl.rename(a, "하하 고민")
    ctl.end(b, NOW)  # 분석 결과 제목이 사용자가 바꾼 이름을 덮어쓰지 않음
    assert db.session(b)["title"] == "가나다 고민" and [s[0] for s in ctl.list_sessions("name")] == [b, a]
    (tmp_path / a).mkdir()
    ctl.delete(a)
    assert db.session(a) is None and not (tmp_path / a).exists()
    assert ctl.delete_all() == 1 and ctl.list_sessions() == []
    assert db.con.execute("SELECT COUNT(*) FROM ANALYSIS").fetchone()[0] == 0


def test_custom_value_tags(make):
    ctl, db, _ = make()
    ctl.add_value_tag("자유")
    with pytest.raises(ValueError):
        ctl.add_value_tag("자유")
    ctl.update_settings(values=["자유", "가족"])
    assert "자유" in ctl.value_options() and "가족" in ctl.value_options()
    ctl.remove_value_tag("자유")
    assert db.profile()["values"] == ["가족"] and "자유" not in ctl.value_options()


def test_new_preset_value_boosts_axis():
    from sojeol.analysis import mindset
    from sojeol.core.models import Axes
    ax = Axes(reversibility=1, relationship=5, long_term=1, feasibility=1, value_fit=1)
    assert mindset.score(ax, ["가족"])[0] < mindset.score(ax, [])[0] == mindset.score(ax, ["직접태그"])[0]


def test_reopen_keeps_goal_button(make):
    ctl, _, _ = make(reply_kind="confirm_goal")
    sid = ctl.start()
    ctl.handle_text(sid, "선택지로 정리하기", chip="sort")
    assert ctl.awaiting_goal(sid)
    ctl3, _, _ = make(reply_kind="confirm_goal")
    assert not ctl3.awaiting_goal(talk(ctl3, 1))  # 하루 이야기에서는 모델이 목표 확인을 내도 버튼 없음 (FR-CONV-01)
    ctl2, _, _ = make()
    assert not ctl2.awaiting_goal(talk(ctl2, 1))


def test_trim_ai_like_opener():
    from sojeol.analysis.structurer import trim_opener
    assert trim_opener("사용자님, 돈도 못 받으니 정말 속상하셨겠어요. 증거는 남아 있어요?") == "증거는 남아 있어요?"
    assert trim_opener("사용자님, 정말 힘드셨겠어요.") == "정말 힘드셨겠어요."
    assert trim_opener("3개월이면 길죠. 증거 있어요?") == "3개월이면 길죠. 증거 있어요?"


def test_trend_one_point_per_session(make):
    from sojeol.ui import render
    ctl, _, _ = make()
    for _ in range(2):
        s = talk(ctl, 1)
        assert ctl.end(s, NOW).status == "DONE"
    t = ctl.trend(NOW)
    assert len(t["points"]) == 2 and not t["empty"]
    fig = render.trend_figure(t, list(render.INDEX))
    assert len(fig.data) == 5 and len(fig.data[0].x) == 2
    assert "seg-s" in render.trend_html(t, False)


def test_report_bookmark_per_round(make):
    """분석할 때마다 대화창에 리포트 안내가 남고, n번째 안내가 n회차 리포트를 다시 엶 (MVP v0.5.0)."""
    from sojeol.core.models import MSG_REPORT
    from sojeol.ui import widgets
    ctl, _, _ = make()
    sid = talk(ctl, 1)
    ctl.end(sid, NOW)
    ctl.keep(sid, "resume")
    ctl.handle_text(sid, "다시 생각해 보니 모임 전에 말하고 싶어요")
    ctl.end(sid, NOW)
    reports = [t for t in ctl.timeline(sid) if t["kind"] == "report"]
    assert len(reports) == 2 and reports[0]["text"] == MSG_REPORT
    assert ctl.output(sid, 1) is not None and ctl.output(sid, 2) is not None and ctl.output(sid, 3) is None
    html = widgets.chat_html(ctl.timeline(sid), ctl.report_titles(sid))
    assert "1번째 추천 순위" in html and "2번째 추천 순위" in html and "추천내역" in html and "bm-tab" in html


def test_rename_up_to_100(make):
    ctl, db, _ = make()
    sid = ctl.start()
    ctl.rename(sid, "가" * 100)
    assert db.session(sid)["title"] == "가" * 100
    with pytest.raises(ValueError):
        ctl.rename(sid, "가" * 101)


def test_confirm_goal_reaction_first_then_goal_with_title(make):
    """목표 확인 턴: 직전 말에 대한 반응이 먼저, 호칭을 넣은 목표 되짚기가 마지막 말풍선 (MVP v0.6.0)."""
    ctl, db, _ = make(reply_kind="confirm_goal")
    ctl.update_settings(user_title="민수님")
    sid = ctl.start()
    ctl.handle_text(sid, "친구가 돈을 안 갚아요", chip="sort")
    ai = [t for t in db.turns(sid) if t["speaker"] == "ai"]
    assert [t["kind"] for t in ai] == ["text", "confirm_goal"]
    assert ai[-1]["text"] == "정확히 하자면, 민수님의 현재 목표가 '돈 돌려받기'인 거죠?"
    assert ctl.awaiting_goal(sid)
    with pytest.raises(ValueError):
        ctl.update_settings(user_title="")


def test_user_title_goes_into_prompts(make):
    ctl, _, fake = make()
    ctl.update_settings(user_title="형")
    sid = talk(ctl, 1)
    seen = []
    import sojeol.analysis.structurer as st
    orig = st.llm.complete_json
    st.llm.complete_json = lambda **kw: (seen.append(kw["system"]) if kw["schema"].__name__ == "TurnReplyOut" else None,
                                         orig(**kw))[1]
    try:
        ctl.handle_text(sid, "더 말할게요")
    finally:
        st.llm.complete_json = orig
    assert seen and "사용자님" not in seen[0] and "형" in seen[0]


def test_medical_flag_does_not_stop_chat(make):
    ctl, db, _ = make()
    sid = ctl.start()
    r = ctl.handle_text(sid, "아까부터 가슴이 조여 와요")
    assert not r.crisis and r.medical == "가슴·호흡" and db.session(sid)["status"] == "ACTIVE"
