"""config.yaml 로드. API 키는 SDK 기본 자격 증명(ant auth login 또는 ANTHROPIC_API_KEY)을 사용.
MWONIL_DB 환경 변수로 DB 경로를 바꿀 수 있음 (시연·확인용 DB 분리)."""
import os
from functools import cache
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


@cache
def load() -> dict:
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    if os.environ.get("MWONIL_DB"):
        cfg["db_path"] = os.environ["MWONIL_DB"]
    return cfg
