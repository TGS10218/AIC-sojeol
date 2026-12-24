"""사용자가 말한 일정 (FR-AUTO-01 계기): 다음 날 소절이가 한 번만 물음.
날짜는 코드가 계산하고 모델은 그 일의 이름만 고름: 작은 모델은 날짜 셈을 자주 틀림."""
import re
from datetime import date, timedelta

from sojeol.analysis import memory
from sojeol.core.models import PlanOut
from sojeol.llm import client as llm

FAR = 60  # 이보다 먼 날은 계기로 쓰지 않음 (그사이 바뀌기 쉬움)
_WEEK = "월화수목금토일"
_SAID = re.compile(r"(?P<near>내일모레|내일|모레|글피)|(?P<n>\d{1,2}) ?일 ?(뒤|후)|(?P<m>\d{1,2})월 ?(?P<d>\d{1,2})일"
                   r"|(?P<past>지난|저번) ?(주)?|(?P<next>다음 ?주|담 ?주)? ?(이번 ?주)? ?(?:(?P<wd>[월화수목금토일])요일|(?P<end>주말))")
_NEAR = {"내일": 1, "모레": 2, "내일모레": 2, "글피": 3}
# 결과를 되물으면 상처가 될 수 있는 일. shortcut: 낱말 규칙이라 돌려 말하면 놓침, 모델 지시(plan.md)와 함께 씀
_SAD = re.compile(r"장례|발인|빈소|조문|영결|제사|기일|49재|추모|재판|이혼|파혼|헤어지|헤어져|이별|면회|영장")


def when(text: str, today: date) -> date | None:
    """문장에 적힌 앞날. 지난 날이거나, 날짜가 분명하지 않거나, 두 달보다 멀면 None."""
    m = _SAID.search(text)
    if not m or m["past"]:
        return None
    if m["near"]:
        day = today + timedelta(days=_NEAR[m["near"]])
    elif m["n"]:
        day = today + timedelta(days=int(m["n"]))
    elif m["m"]:
        try:
            day = date(today.year, int(m["m"]), int(m["d"]))
            day = day if day >= today else day.replace(year=today.year + 1)
        except ValueError:  # 없는 날짜
            return None
    else:
        ahead = (_WEEK.index(m["wd"]) if m["wd"] else 6) - today.weekday()  # 주말은 일요일까지 봄
        if m["next"]:
            ahead += 7
        elif ahead < 0 and "이번" not in m[0]:
            ahead += 7
        day = today + timedelta(days=ahead)
    return day if 0 < (day - today).days <= FAR else None


def extract(lines: list[tuple[str, date]], model: str) -> list[tuple[str, date]]:
    """(사용자 말, 말한 날) 목록 → (일의 이름, 날짜). 날짜가 든 문장만 모델에 보임. 건강·슬픈 일과 문장에 없는 이름은 버림."""
    out = []
    for text, today in lines:
        for s in re.split(r"(?<=[.?!~…])\s+|\n+", text):
            day = when(s, today)
            if day is None or memory.is_health(s) or _SAD.search(s):
                continue
            picked = llm.complete_json(system=llm.prompt("plan.md"), messages=[{"role": "user", "content": s}], schema=PlanOut, model=model)
            what = re.sub(r" ?준비$", "", (picked.what or "").strip(" .\"'"))
            if picked.who == "사용자" and what and what.split()[-1][:2] in s and not memory.is_health(what):
                out.append((what, day))
    return out[:3]
