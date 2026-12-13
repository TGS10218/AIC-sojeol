"""원본 저장 (SDD §3-2-2). USER_PROFILE.media_save_enabled가 1일 때만 data/media/{session_id}/에 저장."""
import shutil
import uuid
from pathlib import Path

from sojeol.store.db import DB


def save(db: DB, save_dir: Path, session_id: str, kind: str, src: str | bytes) -> str | None:
    """src: 파일 경로(복사) 또는 바이트(그대로 저장). 저장 꺼짐이면 None."""
    if not db.profile()["media_save_enabled"]:
        return None
    d = Path(save_dir) / session_id
    d.mkdir(parents=True, exist_ok=True)
    if isinstance(src, bytes):
        p = d / f"{kind}_{uuid.uuid4().hex[:8]}{'.wav' if kind == 'voice' else '.bin'}"
        p.write_bytes(src)
    else:
        p = d / f"{kind}_{uuid.uuid4().hex[:8]}{Path(src).suffix}"
        shutil.copyfile(src, p)
    return str(p)
