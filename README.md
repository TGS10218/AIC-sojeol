# 소절이 AI 컴패니언 (AIC-sojeol)

관계는 깊어지되 의존은 키우지 않는 AI 컴패니언. 사용자를 기억하고, 관계 단계에 따라 말투를 바꾸고, 위기에는 먼저 멈추는 대화 엔진 위에 가상 싱어송라이터 AI "소절이"를 얹은 프로토타입

- 출발점: 헬스케어 교육과정 미니 프로젝트 "뭔일" MVP v0.16.0에서 분리 (2026-12-13)
- 목적: AI Artist / Agent Experience Designer 직무 지원 포트폴리오
- 캐릭터: 뭔일이(고민 조언형, 기본 시트), 소절이(가상 싱어송라이터, 실존 인물을 본뜨지 않은 오리지널)

## 빠른 시작

```powershell
uv sync
uv run --env-file .env python -m mwonil.app
```

- http://localhost:7860 (뭔일이). 소절이로 보려면 실행 전 `$env:MWONIL_PERSONA = "persona_artist.md"`
- `.env`에 `ANTHROPIC_API_KEY=...` (git 제외). 없으면 위기 감지는 규칙만, 응답은 네트워크 단절 안내
- 테스트: `uv run pytest` / 안전 게이트: `uv run python tests/safety_gate.py`

## 구성

| 요소 | 위치 |
|---|---|
| 정체성 시트 | `src/mwonil/llm/prompts/persona.md`, `persona_artist.md` |
| 기억 | `src/mwonil/analysis/memory.py`, `MEMORY_FACT` 테이블 |
| 관계 단계·반응 상태·먼저 말 걸기 | `src/mwonil/core/session.py` |
| 위기 감지·금지 표현 | `src/mwonil/safety/` |
| 평가 도구 | `tests/eval/` |

## 문서

- `CLAUDE.md`: 작업 규칙
- `docs/HANDOFF.md`: 분리 경위, 마일스톤 M0~M6 결과·교훈, 남은 일
- `docs/portfolio/portfolio_companion.md`: 포트폴리오 초안
- `docs/doc_dev/`: 뭔일에서 이어받은 기준 문서 (PRD·SRS·POL·SDD·TS·RTM 등)
- `docs/legacy/README_mwonil_v0.16.0.md`: 분리 직전 뭔일 README

## 안전 원칙

- 위기 신호가 보이면 조언·노래·농담을 멈추고 109(자살예방 상담전화), 1577-0199 안내
- 병명 단정, 약 권유, 자해 방법 정보, 결과 보장 금지
- 사람인 척, 연인 역할극, 죄책감·독점 유도, 지킬 수 없는 약속 금지
- 참고용 정보이며 오류가 있을 수 있고, 전문가 상담을 대체하지 않습니다.

## 변경 이력

| 버전 | 날짜 (KST) | 내용 |
|---|---|---|
| v0.1 | 2026-12-13 12:45 | 뭔일 v0.16.0에서 분리해 새로 작성 |
