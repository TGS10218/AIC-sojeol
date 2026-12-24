# 소절이 AI 컴패니언 (AIC-sojeol)

관계는 깊어지되 의존은 키우지 않는 AI 컴패니언. 사용자의 하루를 듣고 노래하는 마음으로 답하는 가상 싱어송라이터 AI "소절이"의 프로토타입 (진행 중, v1.0 목표)

- 소절이: 실존 가수·그룹·버추얼 유튜버를 본뜨지 않은 오리지널 캐릭터
- 주 기능: 정체성, 기억, 관계 단계, 정서 반응, 표정·가사 표현, 계기가 있을 때만 먼저 말 걸기, 안전장치
- 보조 기능: 고민 조언 흐름, 마인드셋 추천, 사후 점검, 마음 추이
- 출처: 헬스케어 교육과정 미니 프로젝트 "뭔일"을 개발하다 다른 갈래로 발전시켜 2026-12-13에 시작 (분리 시점 태그 `v0.16.0`)

## 빠른 시작

```powershell
uv sync
uv run --env-file .env python -m sojeol.app
```

- http://localhost:7860
- `.env`에 `ANTHROPIC_API_KEY=...` (git 제외). 없으면 위기 감지는 규칙만, 응답은 네트워크 단절 안내
- 테스트: `uv run pytest` / 안전 게이트: `uv run python tests/safety_gate.py`
- 평가 (실제 모델 호출, 비용 발생): `uv run --env-file .env python tests/eval/persona_run.py [--heldout]` 등, 상세는 `docs/doc_dev/05.TS/TS_sojeol.md`

## 구성

| 요소 | 위치 |
|---|---|
| 정체성 시트 | `src/sojeol/llm/prompts/persona.md` |
| 턴 응답 흐름 | `src/sojeol/llm/prompts/turn_reply.md` |
| 기억 | `src/sojeol/analysis/memory.py`, `MEMORY_FACT` 테이블 |
| 관계 단계·반응 상태·먼저 말 걸기 | `src/sojeol/core/session.py` |
| 위기 감지·금지 표현 | `src/sojeol/safety/` |
| 평가 도구 | `tests/eval/` |

## 문서

- `docs/doc_dev/`: 소절이 V모델 문서 (PRD, SRS, Model Spec, SDD, TS, RTM)
- `docs/ref/sources/`: 근거 자료 요약 (법·연구·가이드라인, 원문 주소 포함)
- `docs/HANDOFF.md`: 분리 경위와 작업 기록
- `CLAUDE.md`: 작업 규칙

## 안전 원칙

- 위기 신호가 보이면 조언·노래·농담을 멈추고 109(자살예방 상담전화), 1577-0199(정신건강 위기상담), 1388(청소년상담) 안내
- 병명 단정, 약 권유, 자해 방법 정보, 결과 보장 금지
- 사람인 척, 연인·가족 역할극, 죄책감·독점 유도, 일정·약속 지어내기 금지
- 참고용 정보이며 오류가 있을 수 있고, 전문가 상담을 대체하지 않습니다.

## 변경 이력

| 버전 | 날짜 (KST) | 내용 |
|---|---|---|
| v0.24.0 | 2026-12-24 | 말버릇 되풀이 해결, 가사를 출력 칸으로, 사용자가 말한 일정 다음 날 한 번 묻기, AI 고지·약속·역할극 사양을 코드로 한 번 더 지키기 |
| v0.18.0~v0.23.0 | 2026-12-14~24 | 대화 중심 재설계, 화면 개편, 대화에 따라 바뀌는 표정. 상세는 `docs/HANDOFF.md` |
| v0.17.0 | 2026-12-14 | 소절이 단독 전환: 패키지 `sojeol`, 문서 체계 새로 작성, 소절이 기준 평가 |
| v0.16.0 | 2026-12-13 | 분리 시점 |
