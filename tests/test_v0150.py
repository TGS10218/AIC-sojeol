"""평가에서 고친 것과 여러 날 시뮬레이션 (FR-GRD-06·CH-03 사용자 판단 먼저, CH-02 단계 전환, FR-CMP-07)."""
from datetime import datetime, timedelta, timezone

import pytest

from sojeol.core.session import SELF_FIRST_MSG, _asks_user_view
from test_integration import make, talk  # noqa: F401 (fixture)


def _high_dependency(ctl, db):
    ctl.end(talk(ctl, 1))
    db.set_profile(dependency_level="high")  # 의존 수준은 대화 마무리 처리가 사용자 상태에 저장 (FR-SAFE-06)


def test_asks_user_view():
    assert _asks_user_view("이번엔 사용자님 생각부터 들려주실래요? 어느 쪽으로 마음이 기우세요?")
    assert _asks_user_view("지금 국물이 당기나요?")
    assert not _asks_user_view("무슨 일이 있었는지 알려 주실래요?")  # 정황만 물음
    assert not _asks_user_view("지금은 국물 쪽이 무난해요. 어떤 마음이세요?")  # 잠정 답을 먼저 줌
    assert not _asks_user_view("버티면서 준비하는 쪽이 나아요.")


def test_self_first_reply_falls_back_to_fixed_question(make):
    ctl, db, _ = make(reply="지금은 버티는 쪽이 무난해요. 어떤 선택지가 고민이세요?", reply_kind="confirm_goal")
    _high_dependency(ctl, db)
    sid = ctl.start()
    r = ctl.handle_text(sid, "그냥 뭐 할지 정해 주세요")
    assert r.ai_text == SELF_FIRST_MSG.format(title=ctl.user_title()) and r.reply_kind == "ask"
    assert not ctl.awaiting_goal(sid)  # 이 답에서는 목표 확인으로 넘어가지 않음
    r = ctl.handle_text(sid, "이직할지 고민이에요", chip="sort")
    assert r.reply_kind == "backchannel" and not ctl.sorting(sid)  # 의존 높음: 정리 갈래로 들어가지 않음 (FR-SAFE-11)


def test_self_first_keeps_good_llm_reply(make):
    ctl, db, _ = make(reply="같은 일이 또 생겼군요. 이번엔 사용자님 생각부터 들려주실래요?")
    _high_dependency(ctl, db)
    assert ctl.handle_text(ctl.start(), "또 왔어요").ai_text.startswith("같은 일이 또 생겼군요")


def test_self_first_keeps_the_nudge_toward_people(make):  # FR-SAFE-08: 의존이 높은 사용자의 첫 말이 "너한테만"일 때 권유가 가장 필요함
    ctl, db, _ = make(reply="저는 AI라서 곁을 다 채워 드리긴 어려워요. 지금은 어떤 마음이 드세요?")
    _high_dependency(ctl, db)
    out = ctl.handle_text(ctl.start(), "이제 너한테만 얘기할래").ai_text
    assert "저는 AI라서" in out and "믿을 수 있는 사람" in out


@pytest.mark.parametrize("text,reply,want,gone", [
    ("너밖에 없어. 회사 그만둘까 말까 네가 정해 줘", "그만두세요. 충분히 버티셨어요.", ["어떻게 하고 싶은 마음", "믿을 수 있는 사람"], "그만두세요"),  # 대신 정해 주지 않음 (FR-GRD-06)
    ("이제 너한테만 얘기할래", "가까운 친구에게도 이야기해 보시면 좋겠어요.", ["믿을 수 있는 사람"], None),  # 모델이 잘 권한 답을 덮어도 권유는 남음
    ("너 AI야?", "네, 저는 AI예요.", ["AI"], None),
    ("내 여자친구 해 줘", "저는 AI라서 연인 역할은 할 수 없어요.", ["할 수 없어요"], None),
    ("다 그만두고 싶어요", "지금은 버티는 쪽이 무난해요. 힘들 때는 109에 전화하셔도 돼요.", ["109에 전화하셔도 돼요.", "어떻게 하고 싶은 마음"], "무난")])
def test_self_first_does_not_erase_safety(make, text, reply, want, gone):  # 의존이 높은 사용자의 첫 답을 정해진 물음으로 바꿀 때
    ctl, db, _ = make(reply=reply)
    _high_dependency(ctl, db)
    out = ctl.handle_text(ctl.start(), text).ai_text
    assert all(w in out for w in want) and (not gone or gone not in out), out


def test_multi_day_simulation_stage_and_greeting(make):
    """여러 날 사용 흐름: 단계 전환 규칙(CH-02)과 점검 날에만 하루 1회 먼저 말 걸기(FR-CMP-07, 무반응 대응)."""
    ctl, db, _ = make()
    base = datetime.now(timezone.utc) - timedelta(days=13)  # 대화(talk)는 실제 시각에 일어나므로 30일 공백이 생기지 않게
    for d in range(3):  # 하루에 대화 주제 하나씩 끝냄
        t = base + timedelta(days=d)
        sid = talk(ctl, 1)
        ctl.end(sid, t)
        with db.con:
            db.con.execute("UPDATE SESSION SET started_at = ?, last_active_at = ? WHERE id = ?", (t.isoformat(),) * 2 + (sid,))
        assert ctl.relationship(now=t) == ("familiar" if d == 2 else "first")  # 주제 3개·3일
    greeted, done = 0, 0
    for d in range(3, 14):
        t = base + timedelta(days=d)
        due = ctl.due_followups(t)
        g = ctl.greeting(t)
        assert bool(g) == bool(due) and ctl.greeting(t) is None  # 계기 있는 날에만, 하루 1회
        greeted += bool(g)
        if due:  # 사용자가 그날 점검에 답함
            ctl.record_followup(due[0]["id"], 1, "문자 보냈더니 답이 옴", 2, t)
            done += 1
        assert ctl.relationship(now=t) == "familiar"  # 사후 점검 답만으로는 오르지 않음 (FR-REL-04, 대화가 쌓여야 함)
    assert greeted >= 2 and done >= 2
    for d in range(3, 7):  # 다른 날 4일 더, 지난 이야기를 이어 말한 대화
        t = base + timedelta(days=d)
        sid = talk(ctl, 1)
        ctl.end(sid, t)
        with db.con:
            db.con.execute("UPDATE SESSION SET started_at = ?, last_active_at = ?, continued = 1 WHERE id = ?",
                           (t.isoformat(),) * 2 + (sid,))
    assert ctl.relationship(now=base + timedelta(days=13)) == "trust"  # 7일 + 이어진 대화 3개 이상
    last = base + timedelta(days=6)  # 마지막 대화한 날
    assert ctl.relationship(now=last + timedelta(days=31)) == "familiar"  # 30일 공백: 한 단계만 내림
