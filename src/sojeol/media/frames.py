"""사진 크기 조정, 영상 장면 추출·소리 분리 (SDD §3-2-1). 원본 파일은 처리 후 삭제."""
import io
import os
from pathlib import Path

import av
import numpy as np
from PIL import Image


class MediaError(Exception):
    pass


def check(path: str, types: list[str], max_mb: int) -> str:
    """'image' 또는 'video' 반환, 형식·크기 초과면 MediaError (Model Spec §7)."""
    ext = Path(path).suffix.lower().lstrip(".")
    if ext not in types or os.path.getsize(path) > max_mb * 1024 * 1024:
        raise MediaError(ext)
    return "video" if ext == "mp4" else "image"


def _jpeg(img: Image.Image, max_px: int) -> bytes:
    img = img.convert("RGB")
    img.thumbnail((max_px, max_px))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85)
    return buf.getvalue()


def load_image(path: str, max_px: int = 1568, delete: bool = True) -> bytes:
    try:
        with Image.open(path) as img:
            data = _jpeg(img, max_px)
    except Exception as e:
        raise MediaError(str(e)) from e
    finally:
        if delete:
            Path(path).unlink(missing_ok=True)
    return data


def from_video(path: str, max_frames: int = 5, max_px: int = 1568, delete: bool = True) -> tuple[list[bytes], np.ndarray | None]:
    """균등 간격 장면 최대 max_frames장(JPEG)과 16kHz 모노 float32 소리."""
    try:
        with av.open(path) as c:
            vs = c.streams.video[0]
            dur = float(c.duration or 0) / av.time_base or 1.0
            targets = [dur * (i + 0.5) / max_frames for i in range(max_frames)]
            frames: list[bytes] = []
            for f in c.decode(video=0):
                if f.time is not None and targets and f.time >= targets[0]:
                    frames.append(_jpeg(f.to_image(), max_px))
                    targets.pop(0)
                if not targets:
                    break
        audio = None
        with av.open(path) as c:
            if c.streams.audio:
                rs = av.AudioResampler(format="flt", layout="mono", rate=16000)
                chunks = [r.to_ndarray().reshape(-1) for fr in c.decode(audio=0) for r in rs.resample(fr)]
                audio = np.concatenate(chunks).astype(np.float32) if chunks else None
        return frames, audio
    except av.FFmpegError as e:
        raise MediaError(str(e)) from e
    finally:
        if delete:
            Path(path).unlink(missing_ok=True)
