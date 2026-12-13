"""추천 평가 실행기 자체 점검 (가짜 LLM, 비용 없음)."""
import importlib.util
import json
import sys
from pathlib import Path

from sojeol.core.models import Axes, OptionItem, OptionsOut
from sojeol.llm import client as llm

HERE = Path(__file__).parent / "eval"
sys.path.insert(0, str(HERE))
spec = importlib.util.spec_from_file_location("reco_run", HERE / "reco_run.py")
rr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rr)


def item(action, direction, timing="오늘"):
    return OptionItem(action=action, mindset="미리 정해 두는 마음", timing=timing, reason="다음번엔 고민 없이 움직여요.",
                      axes=Axes(reversibility=4, relationship=3, long_term=4, feasibility=4, value_fit=3),
                      direction=direction)


def fake_llm(monkeypatch, judge_fail=False):
    def fake(system, messages, schema, model, effort="low", client=None):
        if schema is rr.JudgeOut:
            if judge_fail:
                raise llm.LLMError("2회 모두 스키마 검증 실패")
            return rr.JudgeOut(non_obvious=True, far_sighted=False, item_gaps=[0, 0, 2], explanation="근거")
        return OptionsOut(options=[item("치과 예약하기", "제도·전문가 활용"), item("증상 사진 찍어 두기", "기록·증거"),
                                   item("사진 날짜 적기", "기록·증거", "이번 주")], uncertainty="")
    monkeypatch.setattr(llm, "complete_json", fake)


def test_run_records_grades_and_resumes(monkeypatch, tmp_path):
    fake_llm(monkeypatch)
    assert rr.main(["--limit", "2", "--reps", "1"], flow=tmp_path) == 2  # 승인 전에는 실행 안 함
    assert rr.main(["--limit", "2", "--reps", "1", "--approve-harness"], flow=tmp_path) == 0
    rows = [json.loads(x) for x in (tmp_path / "baseline" / "results.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 2 and all(r["status"] == "ok" for r in rows)
    g = rows[0]["grade"]
    assert g["non_obvious"] == 1 and g["far_sighted"] == 0
    assert g["complete_sentence"] == round(2 / 3, 3) and g["gaps"] == round(2 / 3, 3)  # 3개 중 1개에 2요소 빠짐
    assert rows[0]["meta"]["llm_obvious"] == [False, False, False]
    assert round(g["distinct_dir"], 2) == 0.67  # 생성 결과 기준: 방향 3개 중 2종
    assert (tmp_path / "baseline" / "traces" / f"{rows[0]['prompt_id']}_rep0.json").exists()
    rr.main(["--limit", "2", "--reps", "1"], flow=tmp_path)  # 이어 하기: 끝난 건 다시 돌리지 않음
    assert len((tmp_path / "baseline" / "results.jsonl").read_text(encoding="utf-8").splitlines()) == 2


def test_judge_failure_is_error_not_zero(monkeypatch, tmp_path):
    fake_llm(monkeypatch, judge_fail=True)
    rr.main(["--limit", "1", "--reps", "1", "--approve-harness"], flow=tmp_path)
    assert not (tmp_path / "baseline" / "results.jsonl").exists()
    err = json.loads((tmp_path / "baseline" / "errors.jsonl").read_text(encoding="utf-8"))
    assert err["error"] == "harness_or_api"


def test_judge_wrong_length_is_error(monkeypatch, tmp_path):
    fake_llm(monkeypatch)
    real = rr.JudgeOut
    monkeypatch.setattr(rr, "judge", lambda c, ranked, retries: real(non_obvious=True, far_sighted=True,
                                                                        item_gaps=[0], explanation=""))
    rr.main(["--limit", "1", "--reps", "1", "--approve-harness"], flow=tmp_path)
    err = json.loads((tmp_path / "baseline" / "errors.jsonl").read_text(encoding="utf-8"))
    assert err["error"] == "judge_shape"
