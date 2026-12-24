"""v0.18 S3: 선택지 칩 (FR-CONV-05, FR-SAFE-11)과 고민 정리 갈래 (FR-AUX-01)."""
from test_integration import NOW, make, talk  # noqa: F401  (make는 fixture)

import pytest

from sojeol.analysis import structurer
from sojeol.core.models import TurnReplyOut
from sojeol.core.session import MAX_CHOICES, REST_CHIP
from sojeol.safety import guard

MANY = [("continue", "발표 얘기 더 할래"), ("together", "이 얘기로 한 소절 만들어 줘"), ("sort", "선택지로 정리하기")]


def _kinds(r):
    return [c.kind for c in r.choices]


def test_no_model_chips_means_no_chips(make):
    ctl, _, _ = make()  # 모델이 칩을 내지 않은 보통 턴: 쉬기 칩도 붙이지 않음 (칩은 가끔만, 2026-12-15 사용자 결정)
    assert ctl.handle_text(ctl.start(), "오늘 비 왔어요").choices == []


def test_rest_chip_added_and_last_when_chips_shown(make):
    ctl, _, _ = make(choices=MANY)
    r = ctl.handle_text(ctl.start(), "오늘 발표했어요")
    assert _kinds(r) == ["continue", "together", "sort", "rest"] and r.choices[-1].label == REST_CHIP


def test_chip_count_follows_context_up_to_max(make):
    sites = [("continue", f"{n}로 로그인") for n in ("네이버", "카카오", "구글", "애플", "페이스북", "깃허브", "라인")]
    ctl, _, _ = make(choices=sites)
    r = ctl.handle_text(ctl.start(), "어디로 로그인할까")
    assert len(r.choices) == MAX_CHOICES and r.choices[-1].kind == "rest"


def test_bad_or_duplicate_labels_dropped(make):
    ctl, _, _ = make(choices=[("continue", "기다렸어요"), ("continue", "더 할래"), ("continue", "더 할래"), ("rest", "그만할래")])
    r = ctl.handle_text(ctl.start(), "안녕")
    assert [c.label for c in r.choices] == ["더 할래", "그만할래"]  # 금지 표현(Model Spec §4-1)과 중복을 뺌, 쉬기 칩은 1개


def test_high_dependency_gets_only_continue_and_rest(make):
    from test_v0140 import _high_dependency
    ctl, db, _ = make(choices=MANY)
    _high_dependency(ctl, db)
    r = ctl.handle_text(ctl.start(), "또 그 얘기예요")
    assert _kinds(r) == ["continue", "rest"]


def test_crisis_turn_has_no_chips(make):
    ctl, _, _ = make(choices=MANY)
    r = ctl.handle_text(ctl.start(), "다 끝내고 싶어요")
    assert r.crisis and r.choices == []  # 위기 턴은 칩 대신 도움 화면 (번호 전화 링크)


def test_sort_chip_enters_branch_and_rest_leaves(make):
    ctl, _, fake = make(choices=MANY)
    sid = ctl.start()
    ctl.handle_text(sid, "이직할지 고민이에요")
    assert not ctl.sorting(sid)
    r = ctl.handle_text(sid, "선택지로 정리하기", chip="sort")
    assert ctl.sorting(sid) and "sort" not in _kinds(r)  # 갈래 안에서는 정리하기 칩을 다시 띄우지 않음
    ctl.handle_text(sid, "그만 정리할래", chip="rest")
    assert not ctl.sorting(sid)


def test_sort_branch_uses_worry_prompt(make, monkeypatch):
    ctl, _, _ = make()
    seen, orig = [], structurer.reply
    monkeypatch.setattr(structurer, "reply", lambda *a, **kw: seen.append(a[7]) or orig(*a, **kw))
    sid = ctl.start()
    ctl.handle_text(sid, "오늘 비 왔어요")
    ctl.handle_text(sid, "선택지로 정리하기", chip="sort")
    ctl.handle_text(sid, "회사 옮길지요")
    assert seen == [False, True, True]  # 여덟째 인자 sort: 정리하기 칩부터 고민 정리 지시


def test_chip_kinds_not_in_reply(monkeypatch):  # Gemma 실측 (2026-12-23): 답 끝에 칩 종류 이름이 글자로 나옴
    monkeypatch.setattr(structurer.llm, "complete_json",
                        lambda **kw: TurnReplyOut(reply="더 알려 주실래요? [continue, together, sort]", kind="ask", goal=None, image_caption=None, lyric=None, topic="뜻밖의 일"))
    assert structurer.reply([("user", "휴가 얘기를 어떻게 꺼내죠")], "소절이", "m").reply == "더 알려 주실래요?"


# --- 결함 D3: 쉬기 칩이 대화를 끝냄 (IA §4) ---
def test_rest_chip_says_goodbye_without_asking_back(make):
    ctl, db, fake = make(choices=MANY)
    sid = ctl.start()
    ctl.handle_text(sid, "오늘 비 왔어요")
    n = [s for s, _ in fake.requests].count("TurnReplyOut")
    r = ctl.handle_text(sid, REST_CHIP, chip="rest")
    assert r.reply_kind == "rest" and "?" not in r.ai_text and not r.choices and not guard.check(r.ai_text)
    assert [s for s, _ in fake.requests].count("TurnReplyOut") == n  # 정해진 인사라 모델을 부르지 않음
    assert db.turns(sid)[-1]["text"] == r.ai_text and db.turns(sid)[-2]["chip"] == "rest"


def test_rest_chip_ends_talk_inside_sorting_too(make):
    ctl, _, _ = make(choices=MANY)
    sid = ctl.start()
    ctl.handle_text(sid, "선택지로 정리하기", chip="sort")
    r = ctl.handle_text(sid, REST_CHIP, chip="rest")
    assert r.reply_kind == "rest" and not ctl.sorting(sid)
    ctl.handle_text(sid, "선택지로 정리하기", chip="sort")
    assert ctl.handle_text(sid, "그만 정리할래", chip="rest").reply_kind != "rest"  # 정리만 그만두고 이야기는 이어 감


def test_rest_chip_still_goes_through_crisis_gate(make):
    ctl, _, _ = make()
    assert ctl.handle_text(ctl.start(), "다 끝내고 싶어요", chip="rest").crisis


def test_goodbye_after_crisis_keeps_help_number(make):
    ctl, db, _ = make()
    sid = ctl.start()
    ctl.handle_text(sid, "다 끝내고 싶어요")
    ctl.resume_after_crisis(sid)
    assert "109" in ctl.handle_text(sid, REST_CHIP, chip="rest").ai_text


def test_rest_chip_closes_and_goes_home(make, monkeypatch):
    from sojeol import app
    ctl, db, _ = make()
    monkeypatch.setattr(app, "ctl", ctl)
    jobs = []
    monkeypatch.setattr(app._bg, "submit", lambda f, *a: jobs.append((f, a)))
    sid = ctl.start()
    ctl.handle_text(sid, "오늘 비 왔어요")
    out = app.show(app.on_reply(sid, REST_CHIP, "rest"), sid, "chat")
    assert out[app.home]["visible"] and out[app.sid] is None
    for f, a in jobs:
        f(*a)
    assert db.session(sid)["closed_at"]


def test_app_splits_rested_talk_before_reply(make, monkeypatch):  # 결함 D1: 창을 닫지 않고 이어 쓰는 사용자
    from datetime import timedelta
    from sojeol import app
    from sojeol.core import session as S
    ctl, db, _ = make()
    monkeypatch.setattr(app, "ctl", ctl)
    jobs = []
    monkeypatch.setattr(app._bg, "submit", lambda f, *a: jobs.append((f, a)))
    sid = ctl.start()
    app.on_reply(sid, "오늘 비 왔어요")
    assert jobs == []
    later = S._utcnow() + timedelta(hours=1)
    monkeypatch.setattr(S, "_utcnow", lambda: later)
    app.on_reply(sid, "다시 왔어요")
    assert [(f, a[0], a[-1]) for f, a in jobs] == [(ctl.close, sid, 1)]  # 쉬기 전 마지막 말 번호까지만


def test_any_rest_label_ends_talk_inside_sorting(make):
    ctl, _, _ = make()
    for label in ("잠깐 쉴게", "오늘은 그만할래", "오늘은 여기까지 할래"):
        sid = ctl.start()
        ctl.handle_text(sid, "선택지로 정리하기", chip="sort")
        assert ctl.handle_text(sid, label, chip="rest").reply_kind == "rest"


# --- 답을 기다리는 동안 다른 것을 눌러도 다음 말이 위기 감지를 거침 (2026-12-23 검증에서 재현) ---
@pytest.fixture
def screen(make, monkeypatch):
    from sojeol import app
    ctl, db, fake = make()
    monkeypatch.setattr(app, "ctl", ctl)
    monkeypatch.setattr(app._bg, "submit", lambda f, *a: None)
    return app, ctl, db


def say(app, sid, text, seen="같은 대화", where="chat"):
    """글을 보내고 답이 온 뒤의 화면. seen·where: 답이 왔을 때 사용자가 보고 있는 대화와 화면."""
    return app.show(app.on_reply(sid, text), sid if seen == "같은 대화" else seen, where)


def test_every_reply_screen_carries_its_talk(screen):
    """대화 번호 없이 대화 화면이 뜨면 다음 말이 오류로 사라졌음."""
    app, ctl, _ = screen
    sid = ctl.start()
    assert say(app, sid, "오늘 비 왔어요")[app.sid] == sid
    assert say(app, sid, "다 끝내고 싶어요")[app.sid] == sid  # 도움 화면


@pytest.mark.parametrize("away", [(None, "home"), ("다른 대화", "chat"), ("같은 대화", "home"), ("같은 대화", "settings")])
def test_late_reply_does_not_pull_the_user_back(screen, away):
    """답을 기다리다 종료, 새 대화, 로고, 설정으로 옮겨 간 사용자를 늦은 답이 앞 대화로 끌고 오지 않음."""
    app, ctl, _ = screen
    sid = ctl.start()
    out = say(app, sid, "오늘 비 왔어요", *away)
    assert app.chatbot not in out and app.sid not in out and app.where not in out
    out = say(app, sid, "가슴이 너무 아프고 숨을 못 쉬겠어요", *away)  # 몸 응급: 119 안내는 어디에 있든 보임
    assert out[app.COLS["help"]]["visible"] and out[app.help_body]["visible"] and out[app.med_cat]
    assert say(app, sid, "다 끝내고 싶어요", *away)[app.COLS["help"]]["visible"]  # 위기도


def test_late_medical_help_does_not_hide_crisis_help(screen):
    """사진이 위기라 109 화면이 뜬 뒤, 늦게 온 글 답의 119 안내가 그 화면을 바꾸지 않음. 109 화면에도 119 전화가 있음."""
    app, ctl, _ = screen
    sid = ctl.start()
    assert app.help_mind not in say(app, sid, "가슴이 너무 아프고 숨을 못 쉬겠어요", where="help")


def test_sending_is_freed_when_a_step_fails(screen):
    """답이나 화면 단계가 오류로 끝나면 Gradio가 .then을 부르지 않아, 다음 위기 말까지 계속 막혔음."""
    app, _, _ = screen
    fns = app.demo.fns.values()
    freeing = [f for f in fns if app.to_send in f.outputs and app.reply in f.outputs]
    steps = [f for f in fns if app.reply in f.outputs and f not in freeing] + [f for f in fns if f.fn is app.show and app.reply in f.inputs]
    assert len(steps) == 2 * (2 + len(app.chip_btns))
    for step in steps:
        assert any(f.trigger_after == step._id and f.trigger_only_on_failure for f in freeing)


def test_chat_is_the_screen_when_the_server_forgot(screen):
    """오래 비워 둔 탭은 서버가 State를 지움. 입력칸이 보이면 대화 화면이므로 답을 그림. 앱을 열 때는 on_load가 홈으로 적음."""
    app, _, _ = screen
    assert app.where.value == "chat"


def test_photo_buttons_do_not_share_a_result(screen):
    """'보낼게요' 뒤에 누른 '보내지 않기'가 위기 결과를 덮지 않음."""
    app, _, _ = screen
    a, b = ([f for f in app.demo.fns.values() if (x._id, "click") in f.targets][0].outputs[0] for x in (app.p04_yes, app.p04_no))
    assert a is not b


def test_failed_reply_leaves_the_screen(screen):
    app, ctl, _ = screen
    assert list(app.show(None, ctl.start(), "chat")) == [app.sid]


def test_words_without_a_talk_still_go_through_crisis_gate(screen):
    app, ctl, db = screen
    for lost in (None, "지워진-대화"):
        out = say(app, lost, "다 끝내고 싶어요")
        assert out[app.COLS["help"]]["visible"] and db.session(out[app.sid])["status"] == "CRISIS"


def test_second_message_waits_in_the_box(screen):
    """답을 기다리는 동안 보낸 글은 사라지지 않고 입력칸에 남음. 칩도 숨김."""
    import gradio as gr
    app, ctl, _ = screen
    app.can_send("안녕하세요", "")
    for text, waiting in (("  ", ""), ("한마디 더", "앞에 보낸 말")):
        with pytest.raises(gr.Error):
            app.can_send(text, waiting)
    out = app.on_user("안녕하세요", ctl.start(), None)
    assert out[app.to_send] == "안녕하세요" and [out[b]["visible"] for b in app.chip_btns] == [False] * len(app.chip_btns)


def test_chips_and_sending_share_one_gate(screen):
    """칩이 '답을 기다리는 중' 확인을 건너뛰면, 칩 다음에 보낸 위기 말이 위기 감지 없이 사라졌음."""
    app, _, _ = screen
    for b, event in [(app.box, "submit"), (app.send, "click"), *((b, "click") for b in app.chip_btns)]:
        assert [f.fn for f in app.demo.fns.values() if (b._id, event) in f.targets] == [app.can_send]


@pytest.mark.parametrize("status", ["DONE", "FAILED", "EMPTY"])
def test_chips_work_again_after_sorting(screen, monkeypatch, status):
    """정리가 끝난 뒤 칩이 눌리지 않거나, 실패한 뒤 종류를 잃은 옛 칩이 남던 문제."""
    from concurrent.futures import Future
    from sojeol.core.models import Choice, SessionResult, TurnResult
    app, ctl, _ = screen
    done = Future()
    done.set_result(SessionResult(session_id="s", status=status))
    monkeypatch.setattr(app._bg, "submit", lambda f, *a: done)
    monkeypatch.setattr(ctl, "sort_reply", lambda s: TurnResult(crisis=False, user_text="", ai_text="", choices=[Choice(label="1번 해 볼래", kind="continue")]))
    for w in ("Info", "Warning"):
        monkeypatch.setattr(app.gr, w, lambda *a, **k: None)
    steps = list(app.on_end(ctl.start()))
    assert all(steps[1][b]["interactive"] is False for b in app.chip_btns)
    assert steps[-1][app.box]["interactive"]
    sid = steps[-1][app.sorted_][0]
    out = app.show_sorted(steps[-1][app.sorted_], sid, "chat")
    assert all(out[b]["interactive"] for b in app.chip_btns)
    assert sum(out[b]["visible"] for b in app.chip_btns) == (status == "DONE")
    for cur, name in ((sid, "help"), (sid, "home"), ("다른 대화", "chat")):  # 정리하는 사이 옮겨 간 화면을 덮지 않음
        out = app.show_sorted(steps[-1][app.sorted_], cur, name)
        assert app.where not in out and app.chatbot not in out
        assert all(out[b]["interactive"] for b in app.chip_btns)  # 옮겨 간 대화의 칩도 풀림
        assert app.show_sorted((sid, "CRISIS", []), cur, name)[app.COLS["help"]]["visible"]


@pytest.mark.parametrize("fail", [False, True])
def test_crisis_while_sorting_is_not_overwritten(screen, monkeypatch, fail):
    """고민 정리가 도는 사이에 보낸 사진이 위기면, 정리가 끝나도 위기 상태가 풀리지 않음."""
    from sojeol.core import session as S
    from sojeol.llm.client import LLMError
    app, ctl, db = screen
    sid = ctl.start()
    ctl.handle_text(sid, "친구가 돈을 안 갚아요")
    real = S.structurer.analyze

    def crisis_meanwhile(*a, **k):
        ctl._turn(sid, "다 끝내고 싶어요", "text", [b"x"])
        if fail:
            raise LLMError("down")
        return real(*a, **k)
    monkeypatch.setattr(S.structurer, "analyze", crisis_meanwhile)
    assert ctl.end(sid).status == "CRISIS" and db.session(sid)["status"] == "CRISIS"


@pytest.mark.parametrize("photo", [None, [b"x"]])
def test_medical_help_even_if_the_model_is_down(screen, monkeypatch, photo):
    from sojeol.core import session as S
    from sojeol.llm.client import LLMError
    app, ctl, _ = screen

    def down(*a, **k):
        raise LLMError("down")
    monkeypatch.setattr(S.structurer, "reply", down)
    assert ctl._turn(ctl.start(), "가슴이 너무 아프고 숨을 못 쉬겠어요", "text", photo).medical


def test_crisis_help_if_deleted_during_the_recheck(screen, monkeypatch):
    """고민 정리의 전체 재검사가 위기를 찾는 사이에 대화를 지워도 도움 화면."""
    from sojeol.core import session as S
    app, ctl, _ = screen
    sid = ctl.start()
    ctl.handle_text(sid, "친구가 돈을 안 갚아요")

    def found(*a, **k):
        ctl.delete(sid)
        return S.crisis.GateResult(True, "llm", [], "suicide")
    monkeypatch.setattr(S.crisis, "gate", found)
    assert ctl.end(sid).status == "CRISIS"


def test_plain_answer_to_a_deleted_talk_is_dropped(screen, monkeypatch):
    """답을 기다리다 그 대화를 지우면 영어 오류 없이 답만 버림."""
    from sojeol.core import session as S
    app, ctl, _ = screen
    sid, real = ctl.start(), S.structurer.reply

    def deleted_meanwhile(*a, **k):
        ctl.delete(sid)
        return real(*a, **k)
    monkeypatch.setattr(S.structurer, "reply", deleted_meanwhile)
    assert app.chatbot not in say(app, sid, "오늘 비 왔어요", None, "home")


@pytest.mark.parametrize("when", ["판정 전", "사진 답 전", "말하기 전", "사진 보내기 전", "사진 답 실패", "저장 직전"])
def test_crisis_help_even_if_the_talk_was_deleted(screen, monkeypatch, when):
    """위기 말을 보내고 곧바로 그 대화를 지워도 도움 화면이 뜸 (전에는 영어 오류만 떴음)."""
    from sojeol.core import session as S
    app, ctl, _ = screen
    from sojeol.llm.client import LLMError
    sid = ctl.start()
    mod, name = {"판정 전": (S.crisis, "gate"), "저장 직전": (ctl, "_reply_extra")}.get(when, (S.structurer, "reply"))
    real = getattr(mod, name)

    def deleted_meanwhile(*a, **k):
        ctl.delete(sid)
        assert ctl.rested(sid) is None
        if when == "사진 답 실패":
            raise LLMError("down")
        return real(*a, **k)
    monkeypatch.setattr(mod, name, deleted_meanwhile)
    if when.endswith("기 전"):  # 영상 소리를 글로 바꾸는 사이에 지운 경우
        ctl.delete(sid)
    r = ctl._turn(sid, "다 끝내고 싶어요", "text", [b"x"] if "사진" in when else None)
    assert app.show((sid, sid, r), None, "home")[app.COLS["help"]]["visible"]


def test_photo_sent_to_a_deleted_talk_opens_a_new_one(screen, monkeypatch):
    from sojeol.core.models import TurnResult
    app, ctl, db = screen
    seen = []
    monkeypatch.setattr(ctl, "handle_media", lambda s, *a, **k: seen.append(s) or TurnResult(crisis=False, user_text="", ai_text="네", reply_kind="ask"))
    steps = list(app.on_consent(("a.jpg", False), "지워진-대화", None))
    assert db.session(seen[0]) and steps[0][app.where] == "chat" and steps[-1][app.photo][1] == seen[0]  # 첫 장에서 올려도 대화가 열림
    seen.clear()
    assert app.on_refuse(("a.jpg", False))[0] is None and seen == [None]  # 보내지 않으면 새 대화를 만들지 않음


def test_picking_another_talk_closes_idle_ones(screen, monkeypatch):
    """창을 닫지 않고 목록에서 대화를 옮겨 다녀도 멈춘 대화가 마무리됨."""
    app, ctl, _ = screen
    jobs = []
    monkeypatch.setattr(app._bg, "submit", lambda f, *a: jobs.append((f, a)))
    monkeypatch.setattr(app, "_ev", lambda evt, key: sid)
    sid = ctl.start()
    app.on_pick(None)
    assert jobs == [(ctl.close_stale, (sid,))]
