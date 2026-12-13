"""무음 기반 턴 종료 감지 (SDD §3-2). 0.5초 청크의 RMS로 무음 길이를 누적."""
from dataclasses import dataclass

import numpy as np


@dataclass
class VadState:
    started: bool = False   # 발화 시작 여부
    silence: float = 0.0    # 누적 무음 초
    force_end: bool = False # 마이크 버튼 재클릭


def is_turn_end(chunk: np.ndarray, sr: int, state: VadState, silence_sec: float = 60, rms_th: float = 0.01) -> bool:
    x = chunk.astype(np.float32)
    if x.ndim > 1:
        x = x.mean(axis=1)
    if np.abs(x).max(initial=0) > 1.5:  # int16 입력
        x = x / 32768
    loud = float(np.sqrt(np.mean(x ** 2))) if x.size else 0.0
    if loud >= rms_th:
        state.started, state.silence = True, 0.0
    elif state.started:
        state.silence += len(x) / sr
    return state.force_end or (state.started and state.silence >= silence_sec)
