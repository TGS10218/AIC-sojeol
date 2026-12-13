"""응답 음성 (F7(음성 응답), Could, 기본 꺼짐). 실패하면 None으로 말풍선만 표시."""
import logging
import tempfile
from pathlib import Path

log = logging.getLogger(__name__)
ASSETS = Path(__file__).resolve().parents[3] / "assets" / "audio"


def _melo(text: str, path: str) -> None:
    # shortcut: MeloTTS는 별도 설치(pip install git+https://github.com/myshell-ai/MeloTTS) 필요, 설치 전에는 ImportError → None
    from melo.api import TTS
    TTS(language="KR", device="cpu").tts_to_file(text, 0, path)


def speak(text: str, engine: str = "melo") -> str | None:
    path = tempfile.NamedTemporaryFile(suffix=".wav", delete=False).name
    try:
        {"melo": _melo}[engine](text, path)
        return path
    except Exception as e:
        log.warning("TTS 실패, 말풍선만 표시: %s", e)
        Path(path).unlink(missing_ok=True)
        return None


def fixed(name: str) -> str | None:
    """assets/audio/{crisis,backchannel}.mp3, 파일이 없으면 None."""
    p = ASSETS / f"{name}.mp3"
    return str(p) if p.exists() else None
