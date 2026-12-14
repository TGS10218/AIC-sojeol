"""MVP v0.7.0: 추천 다양성, 사용자별 가중치, 목표 확인 상한, 말투 제안, 피드백, 위기 오판 신고, 데이터 관리, 화면 렌더링."""
import json
from datetime import timedelta
from pathlib import Path

from sojeol.analysis import mindset
from sojeol.core.models import AXES, Axes, OptionItem, StructureOut
from sojeol.ui import render
from test_integration import NOW, STRUCT, make, talk  # noqa: F401 (fixture)


def _o(direction, v):
    return OptionItem(action=direction, mindset="~하는 마음", timing="오늘", reason="r", direction=direction,
                      axes=Axes(**dict.fromkeys(AXES, v)))


def test_same_direction_keeps_only_best_when_enough_items():
    r = mindset.rank([_o("상대와 대화", 5), _o("상대와 대화", 4), _o("자기 돌봄", 3), _o("기록·증거", 2)], [])
    assert [x.direction for x in r] == ["상대와 대화", "자기 돌봄", "기록·증거"] and r[0].axes.reversibility == 5


def test_same_direction_fills_up_to_minimum():
    r = mindset.rank([_o("상대와 대화", 5), _o("상대와 대화", 4), _o("자기 돌봄", 3)], [])
    assert [x.direction for x in r] == ["상대와 대화", "자기 돌봄", "상대와 대화"]  # 겹친 항목은 맨 뒤


def test_personal_mult_learns_from_followups():
    high_rev = dict.fromkeys(AXES, 3) | {"reversibility": 5}
    m = mindset.personal_mult([(high_rev, 1)] * 3)
    assert m["reversibility"] > 1 and m["relationship"] == 1
    assert mindset.personal_mult([(high_rev, 5)] * 50)["reversibility"] == 0.7  # 하한


def test_goal_confirm_capped_and_button_stays(make):
    ctl, db, _ = make(reply_kind="confirm_goal")
    sid = ctl.start()
    for i, t in enumerate(["선택지로 정리하기", "지훈이가 돈을 안 갚아요", "200만 원이에요"]):
        ctl.handle_text(sid, t, chip="sort" if i == 0 else None)
    kinds = [t["kind"] for t in db.turns(sid) if t["speaker"] == "ai"]
    assert kinds.count("confirm_goal") == 2 and ctl.awaiting_goal(sid)


def test_tone_offer_once_after_four_user_turns(make):
    ctl, db, _ = make()
    sid = ctl.start()
    offers = [ctl.handle_text(sid, f"말 {i}").offer_tone for i in range(6)]
    assert offers == [False, False, False, True, False, False]
    ctl.answer_tone_offer(True)
    ctl.update_settings(tone="direct")
    assert "직설" in ctl._reply_extra(sid)


def test_memory_and_crisis_history_go_into_reply_prompt(make):
    ctl, db, fake = make()
    ctl.end(talk(ctl, 1), NOW)
    sid = ctl.start()
    extra = ctl._reply_extra(sid, "지훈이가 빌려간 돈을 아직도 안 갚아요")  # v0.12.0: 지금 이야기와 이어지는 지난 대화만
    assert "지난 대화" in extra and "친구에게 빌려준 돈" in extra
    db.add_crisis_event(sid, 0, "rule", ["R01"], "suicide")
    assert "위기 신호" in ctl._reply_extra(sid)


def test_feedback_false_alarm_export_retention(make, tmp_path):
    ctl, db, _ = make()
    sid = talk(ctl, 1)
    out = ctl.end(sid, NOW).output
    assert out.analysis_id and out.summary == ""
    assert ctl.feedback(out.analysis_id, 1, vote="up") == {"vote": "up", "done": False}
    assert ctl.feedback(out.analysis_id, 1, done=True) == {"vote": "up", "done": True}
    assert ctl.feedback(out.analysis_id, 1, vote="") == {"vote": None, "done": True}
    db.add_crisis_event(sid, 0, "llm", [], "suicide")
    assert ctl.report_false_alarm(sid) and not ctl.report_false_alarm(sid)
    db.set_profile(dev_pw="secret-hash")
    data = json.loads(ctl.export_json(tmp_path / "x.json").read_text(encoding="utf-8"))
    assert "dev_pw" not in data["USER_PROFILE"][0] and data["OPTION_FEEDBACK"][0]["done_at"]
    ctl.update_settings(retention_days=30)
    assert ctl.apply_retention(NOW + timedelta(days=10)) == 0
    assert ctl.apply_retention(NOW + timedelta(days=400)) == 1
    assert db.turns(sid) == [] and ctl.output(sid) is not None  # 원문만 지우고 분석은 남김
    t = ctl.trend(NOW + timedelta(days=400))
    assert t["done_items"] and t["done_items"][0]["action"]


def test_emotion_points_sum_100_sorted():
    pts = render.to_points({"슬픔": 0.333, "분노": 0.333, "불안": 0.334})
    assert sum(v for _, v in pts) == 100 and pts[0][0] == "불안" and [v for _, v in pts] == sorted([v for _, v in pts], reverse=True)


def test_score_talk_bands_and_title():
    assert render.score_talk("wellbeing_score", 50, "민수님").startswith("50점! 기분도 활기도 중립")
    assert "민수님의 흥미거리" in render.score_talk("depression_score", 70, "민수님")
    assert render.score_talk("anxiety_score", 100, "x").startswith("100점!")


def test_status_html_points_next_to_name_and_citation():
    from types import SimpleNamespace as NS
    o = NS(session={"duration_sec": 60, "turns": 2}, depression_score=10, anxiety_score=20, stress_score=30,
           insomnia_score=40, wellbeing_score=50,
           session_report={"emotion_mix": {"슬픔": 0.3, "불안": 0.7}, "emotion_notes": {}})
    html = render.status_html(o, "민수님")
    assert "<b class='pt'>50점</b>" in html and "중립" in html
    assert html.index("불안") < html.index("슬픔")  # 높은 순
    assert render.EMO_DESC["슬픔"] in html and "Cowen" in html and "100점" in html


def test_trend_has_no_lines_and_delta_chart_handles_missing():
    t = {"points": [], "start": NOW, "end": NOW, "vs_yesterday": None, "vs_week": None, "empty": True}
    assert render.trend_figure(t, ["depression_score"]).data[0].mode == "markers"
    assert not render.delta_figure(t).data
    t["vs_week"] = dict.fromkeys(render.INDEX, 0) | {"wellbeing_score": 5, "depression_score": -3}
    f = render.delta_figure(t)
    assert list(f.data[0].y)[0] == -3 and f.data[0].marker.color[0] == "#14B8A6"  # 우울도가 내려가면 좋아짐


def test_structure_summary_and_27_emotions():
    st = StructureOut(**{**STRUCT, "summary": "요약"})
    assert st.summary == "요약" and len(render.EMO_DESC) == 27
