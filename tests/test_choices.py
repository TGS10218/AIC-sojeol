"""v0.18 S3: 선택지 칩 (FR-CONV-05, FR-SAFE-11)과 고민 정리 갈래 (FR-AUX-01)."""
from test_integration import NOW, make, talk  # noqa: F401  (make는 fixture)

from sojeol.core.session import MAX_CHOICES, REST_CHIP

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
    from sojeol.analysis import structurer
    ctl, _, _ = make()
    seen, orig = [], structurer.reply
    monkeypatch.setattr(structurer, "reply", lambda *a, **kw: seen.append(a[-1]) or orig(*a, **kw))
    sid = ctl.start()
    ctl.handle_text(sid, "오늘 비 왔어요")
    ctl.handle_text(sid, "선택지로 정리하기", chip="sort")
    ctl.handle_text(sid, "회사 옮길지요")
    assert seen == [False, True, True]  # 마지막 인자 sort: 정리하기 칩부터 고민 정리 지시
