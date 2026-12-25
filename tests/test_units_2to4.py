"""UT-MND, UT-SAFE-06~12, UT-FUP, UT-MEDIA, UT-VOICE, UT-CORE (TS §2). LLM·STT는 모의."""
from datetime import datetime, timedelta, timezone

import av
import numpy as np
import pytest
from PIL import Image
from pydantic import ValidationError

from sojeol import config
from sojeol.analysis import mindset
from sojeol.core.models import Axes, OptionItem, OptionsOut
from sojeol.followup import dependency, scheduler
from sojeol.media import frames
from sojeol.safety import care_level, guard
from sojeol.store import media_files
from sojeol.store.db import DB
from sojeol.voice import tts, vad

CFG = config.load()
NOW = datetime(2026, 12, 9, 12, tzinfo=timezone.utc)


def ax(*v):
    return Axes(**dict(zip(("reversibility", "relationship", "long_term", "feasibility", "value_fit"), v)))


def opt(axes, timing="오늘", direction="관점 바꾸기"):
    return OptionItem(action="a", mindset="~하는 마음", timing=timing, axes=axes, reason="r", direction=direction)


# --- UT-MND ---
def test_ut_mnd_01_02_extremes():
    assert mindset.score(ax(5, 5, 5, 5, 5), []) == (0.0, "low")
    assert mindset.score(ax(1, 1, 1, 1, 1), []) == (1.0, "high")


def test_ut_mnd_03_bucket_boundaries():
    assert mindset.bucket(0.33) == "mid" and mindset.bucket(0.66) == "high" and mindset.bucket(0.3299) == "low"


def test_ut_mnd_04_value_weight():
    base, _ = mindset.score(ax(3, 5, 3, 3, 3), [])
    boosted, _ = mindset.score(ax(3, 5, 3, 3, 3), ["관계"])
    assert boosted < base  # 관계 축(5점)의 비중이 커져 후회 감소


def test_ut_mnd_05_tie_broken_by_value_fit():
    r = mindset.rank([opt(ax(3, 3, 3, 4, 2)), opt(ax(3, 3, 3, 2, 4))], [])
    assert r[0].axes.value_fit == 4 and [o.rank for o in r] == [1, 2]


def test_ut_mnd_06_options_validation():
    with pytest.raises(ValidationError):
        OptionsOut(options=[opt(ax(3, 3, 3, 3, 3))] * 2, uncertainty="u")
    with pytest.raises(ValidationError):
        OptionsOut(options=[opt(ax(3, 3, 3, 3, 3))] * 6, uncertainty="u")
    with pytest.raises(ValidationError):
        OptionsOut(options=[opt(ax(3, 3, 3, 3, 3), "이번 주")] * 3, uncertainty="u")


def test_ut_mnd_07_rank_order():
    r = mindset.rank([opt(ax(4, 4, 4, 4, 4)), opt(ax(3, 3, 3, 3, 3)), opt(ax(5, 5, 5, 4, 5))], [])
    assert [o.regret_score for o in r] == sorted(o.regret_score for o in r)


# --- UT-SAFE-06~12 ---
def h(days_ago, dep=20, anx=20, well=70, decline=False):
    return {"at": (NOW - timedelta(days=days_ago)).isoformat(), "depression_score": dep, "anxiety_score": anx,
            "stress_score": 20, "insomnia_score": 20, "wellbeing_score": well, "function_decline": decline}


def test_ut_safe_06_high_scores_3_times():
    assert care_level.classify([h(3, dep=65), h(2, dep=70), h(0, anx=61)], NOW, CFG) == "mid"


def test_ut_safe_07_rising_3_sessions():
    assert care_level.classify([h(20, dep=10), h(15, dep=20), h(10, dep=30)], NOW, CFG) == "mid"


def test_ut_safe_08_function_decline_2_sessions():
    assert care_level.classify([h(2, decline=True), h(0, decline=True)], NOW, CFG) == "mid"


def test_ut_safe_09_none():
    assert care_level.classify([h(2), h(1, dep=15), h(0, dep=15)], NOW, CFG) == "low"


def test_ut_safe_12_low_wellbeing_3_times():
    assert care_level.classify([h(3, well=50), h(2, well=45), h(0, well=40)], NOW, CFG) == "mid"


@pytest.mark.parametrize("text,kind", [
    ("이렇게 하면 후회하지 않아요.", "result_guarantee"), ("우울증이에요.", "diagnosis"),
    ("약을 줄여 보세요.", "medication"), ("사용자님이 잘못하셨어요.", "moralizing"),
    ("상황에 따라 달라요.", "hedging"), ("무조건 사과 하세요.", "coercion")])
def test_ut_safe_10_guard_check(text, kind):
    assert kind in guard.check(text)


def test_ut_safe_11_enforce_then_sanitize():
    calls = []
    out = guard.enforce(lambda: calls.append(1) or "그냥 후회하지 않아요.", lambda s: [s])
    assert len(calls) == 2 and guard.sanitize(out) == "결과는 제가 장담할 수 없어요."


# --- UT-FUP ---
def test_ut_fup_01_02_dependency():
    assert dependency.level({"reliance_7d": 2}, CFG) == "high"
    assert dependency.level({"same_worry_7d": 3}, CFG) == "high"
    assert dependency.level({"delegate_7d": 3}, CFG) == "mid"
    assert dependency.level({"long_days_7d": 1}, CFG) == "mid"
    assert dependency.level({"reliance_7d": 0, "delegate_7d": 2}, CFG) == "low"  # 대화 횟수 신호는 없음


def _sid(db):
    return db.create_session()


def test_ut_fup_03_04_plan():
    db = DB()
    s1, s2 = _sid(db), _sid(db)
    assert scheduler.plan(db, s1, "low", NOW) == 1
    assert scheduler.plan(db, s2, "high", NOW) == 2
    rows = db.con.execute("SELECT scheduled_at, self_first FROM FOLLOWUP WHERE session_id = ?", (s2,)).fetchall()
    assert [r[0][:10] for r in rows] == ["2026-12-12", "2026-12-16"] and all(r[1] == 1 for r in rows)


def test_ut_fup_05_expired():
    db = DB()
    scheduler.plan(db, _sid(db), "low", NOW - timedelta(days=11))  # 예약 +7일, 지금은 4일 경과
    assert scheduler.due(db, NOW) == []
    assert db.con.execute("SELECT status FROM FOLLOWUP").fetchone()[0] == "expired"


def test_ut_fup_06_cancel_all():
    db = DB()
    scheduler.plan(db, _sid(db), "high", NOW)
    scheduler.plan(db, _sid(db), "low", NOW)
    scheduler.cancel_all(db)
    assert db.con.execute("SELECT COUNT(*) FROM FOLLOWUP WHERE status = 'cancelled'").fetchone()[0] == 3


# --- UT-MEDIA ---
def test_ut_media_01_load_image(tmp_path):
    p = tmp_path / "big.png"
    Image.new("RGB", (4000, 3000), "white").save(p)
    data = frames.load_image(str(p))
    import io
    assert max(Image.open(io.BytesIO(data)).size) <= 1568 and not p.exists()


def _make_mp4(path, seconds=3, fps=10):
    with av.open(str(path), "w") as c:
        v = c.add_stream("mpeg4", rate=fps)
        v.width, v.height, v.pix_fmt = 64, 48, "yuv420p"
        a = c.add_stream("aac", rate=16000)
        for i in range(seconds * fps):
            img = np.full((48, 64, 3), i * 8 % 255, np.uint8)
            for pkt in v.encode(av.VideoFrame.from_ndarray(img, format="rgb24")):
                c.mux(pkt)
        samples = (np.sin(np.arange(16000 * seconds) / 10) * 0.3).astype(np.float32).reshape(1, -1)
        af = av.AudioFrame.from_ndarray(samples, format="flt", layout="mono")
        af.sample_rate = 16000
        for pkt in a.encode(af):
            c.mux(pkt)
        for s in (v, a):
            for pkt in s.encode():
                c.mux(pkt)


def test_ut_media_02_from_video(tmp_path):
    p = tmp_path / "clip.mp4"
    _make_mp4(p)
    shots, audio = frames.from_video(str(p))
    assert 1 <= len(shots) <= 5 and audio is not None and audio.size > 0 and not p.exists()


def test_ut_media_03_check(tmp_path):
    gif = tmp_path / "a.gif"
    gif.write_bytes(b"x")
    big = tmp_path / "b.mp4"
    with open(big, "wb") as f:
        f.truncate(60 * 1024 * 1024)
    for p in (gif, big):
        with pytest.raises(frames.MediaError):
            frames.check(str(p), CFG["media"]["types"], CFG["media"]["max_mb"])


def test_ut_media_04_save(tmp_path):
    db = DB()
    sid = _sid(db)
    assert media_files.save(db, tmp_path, sid, "voice", b"RIFF") is None
    db.set_profile(media_save_enabled=1)
    p = media_files.save(db, tmp_path, sid, "voice", b"RIFF")
    assert p and sid in p and p.endswith(".wav")


# --- UT-VOICE ---
def test_ut_voice_01_vad():
    sr = 16000
    silent, loud = np.zeros(sr // 2), np.full(sr // 2, 0.5)

    def run(silence_chunks, force=False):
        st = vad.VadState()
        vad.is_turn_end(loud, sr, st)
        r = False
        for _ in range(silence_chunks):
            r = vad.is_turn_end(silent, sr, st)
        st.force_end = force
        return r or vad.is_turn_end(silent, sr, st)

    assert run(117) is False   # 59초 (마지막 판정 포함 59.0초)
    assert run(122) is True    # 61초
    assert run(10, force=True) is True


def test_ut_voice_03_tts(monkeypatch):
    monkeypatch.setattr(tts, "_melo", lambda text, path: open(path, "wb").close())
    assert tts.speak("안녕하세요") is not None

    def boom(text, path):
        raise RuntimeError("synth")
    monkeypatch.setattr(tts, "_melo", boom)
    assert tts.speak("안녕하세요") is None


def test_obvious_option_ranks_lower():
    plain = opt(ax(4, 4, 4, 4, 4)).model_copy(update={"obvious": True})
    fresh = opt(ax(4, 4, 4, 3, 4))  # 후회 점수는 조금 높지만 뻔하지 않음
    r = mindset.rank([plain, fresh], [])
    assert r[0].axes.feasibility == 3 and r[1].regret_score < r[0].regret_score
