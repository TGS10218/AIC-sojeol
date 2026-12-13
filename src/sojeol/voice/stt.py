"""faster-whisper 로컬 전사 (SDD §3-2). 음성은 PC 밖으로 나가지 않음."""
import logging
from functools import cache

import numpy as np

log = logging.getLogger(__name__)  # STT 오류는 발생 위치(voice)로 기록


def to_16k_mono(sr: int, audio: np.ndarray) -> np.ndarray:
    x = audio.astype(np.float32)
    if np.issubdtype(audio.dtype, np.integer):  # 브라우저 녹음은 int16, 작은 소리도 dtype으로 판단
        x = x / float(np.iinfo(audio.dtype).max + 1)
    if x.ndim > 1:
        x = x.mean(axis=1)
    if sr != 16000 and x.size:
        # shortcut: 선형 보간 리샘플, CER(EV-01)이 기준 미달이면 PyAV 리샘플러로 교체
        n = int(len(x) * 16000 / sr)
        x = np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.float32)
    return x


class STTUnavailable(Exception):
    """음성 인식 엔진을 불러올 수 없음 (예: Windows에 VC++ 런타임 없음)."""


@cache
def _model(name: str, compute_type: str):
    try:
        from faster_whisper import WhisperModel  # 첫 사용 때 모델을 내려받음 (시연 전 미리 실행)
    except (ImportError, OSError) as e:
        # ctranslate2.dll은 msvcp140.dll이 필요: winget install Microsoft.VCRedist.2015+.x64
        raise STTUnavailable(f"{e} (Windows면 Microsoft Visual C++ 재배포 패키지 설치 필요)") from e
    return WhisperModel(name, device="cpu", compute_type=compute_type)


def transcribe(audio16k: np.ndarray, model: str = "small", compute_type: str = "int8") -> str:
    if audio16k is None or audio16k.size < 1600:  # 0.1초 미만
        return ""
    segments, _ = _model(model, compute_type).transcribe(audio16k, language="ko", vad_filter=True)
    return " ".join(s.text.strip() for s in segments).strip()
