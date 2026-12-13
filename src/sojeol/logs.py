"""실행 로그를 날짜 폴더(logs/log_YYMMDD, KST)에 발생 위치·성격별 파일로 나눠 남김.

파일 이름: <위치>_<성격>.log  예) voice_error.log, llm_warning.log, external_info.log
- 위치: sojeol 하위 패키지(voice, llm, safety, core, analysis, store, media, followup, ui, app), 그 밖의 라이브러리는 external
- 성격: error(ERROR 이상), warning, info(INFO 이하)
- 유형: 각 줄의 [유형] 칸 (위치별 업무 영역 + 예외 이름)
logging을 거치지 않고 콘솔(stderr)에 찍히는 출력도 console_stderr.log에 함께 남김.
날짜가 바뀌면 다음 기록부터 새 날짜 폴더에 씀.
"""
import logging
import sys
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9))
TYPES = {"voice": "음성인식", "llm": "LLM호출", "safety": "안전·위기", "core": "세션처리", "analysis": "분석",
         "store": "저장", "media": "사진·영상", "followup": "사후점검", "ui": "화면", "app": "화면", "external": "외부라이브러리"}


def _day_dir(root: Path) -> Path:
    d = root / f"log_{datetime.now(KST):%y%m%d}"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _area(name: str) -> str:
    parts = name.split(".")
    if parts[0] == "sojeol" and len(parts) > 1 and parts[1] in TYPES:
        return parts[1]
    return "external"


def _nature(level: int) -> str:
    return "error" if level >= logging.ERROR else "warning" if level >= logging.WARNING else "info"


class DailyRouter(logging.Handler):
    def __init__(self, root: Path):
        super().__init__()
        self.root = root
        self.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] [%(kind)s] %(name)s:%(lineno)d %(message)s"))
        self.formatter.converter = lambda t: datetime.fromtimestamp(t, KST).timetuple()

    def emit(self, record: logging.LogRecord) -> None:
        try:
            area = _area(record.name)
            exc = f"/{record.exc_info[0].__name__}" if record.exc_info and record.exc_info[0] else ""
            record.kind = TYPES[area] + exc
            path = _day_dir(self.root) / f"{area}_{_nature(record.levelno)}.log"
            with self.lock, open(path, "a", encoding="utf-8") as f:
                f.write(self.format(record) + "\n")
        except Exception:
            self.handleError(record)


class _Tee:
    """stderr로 바로 찍히는 출력(트레이스백 등)을 콘솔과 파일에 함께 씀."""

    def __init__(self, stream, root: Path):
        self.stream, self.root = stream, root

    def write(self, s: str) -> int:
        self.stream.write(s)
        if s.strip():
            with open(_day_dir(self.root) / "console_stderr.log", "a", encoding="utf-8") as f:
                f.write(f"{datetime.now(KST):%Y-%m-%d %H:%M:%S} {s.rstrip()}\n")
        return len(s)

    def __getattr__(self, name):
        return getattr(self.stream, name)


def setup(root: Path) -> None:
    root_logger = logging.getLogger()
    if any(isinstance(h, DailyRouter) for h in root_logger.handlers):
        return
    root_logger.setLevel(logging.INFO)
    root_logger.addHandler(DailyRouter(root))
    console = logging.StreamHandler(sys.__stderr__)  # 콘솔 출력은 원래 stderr로 (Tee 중복 방지)
    console.setLevel(logging.WARNING)
    console.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))
    root_logger.addHandler(console)
    logging.captureWarnings(True)
    sys.stderr = _Tee(sys.stderr, root)
    log = logging.getLogger("sojeol.app")
    sys.excepthook = lambda t, v, tb: log.critical("처리되지 않은 예외", exc_info=(t, v, tb))
    threading.excepthook = lambda a: log.critical("스레드 예외", exc_info=(a.exc_type, a.exc_value, a.exc_traceback))
