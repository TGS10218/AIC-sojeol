# SDD 설계서: 소절이 (아키텍처 + 모듈)

| 항목 | 내용 |
|---|---|
| 문서 버전 | v0.1 (초안) |
| 작성일 | 2026-12-14 01:56 (KST) |
| 작성자 | Claude Code |
| 기준 문서 | SRS_sojeol v0.1, POL_sojeol v0.1 |
| 기준 코드 | v0.17.0 (`src/sojeol/`) |
| 검증 짝 | TS §2 단위, §3 통합 |

---

## 1. 개요

- 시스템 아키텍처(구성·흐름)와 모듈 상세(인터페이스·프롬프트·데이터)를 한 문서에 둠
- 함수 시그니처의 정본은 코드. 이 문서는 구조와 설계 이유를 적음

---

## 2. 전체 구성

```mermaid
flowchart LR
  U[사용자<br/>브라우저·휴대폰 WebView] --> APP[app.py<br/>Gradio 화면]
  APP --> S[core/session.py<br/>SessionController]
  S --> SAFE[safety/<br/>위기·마스킹·금지 표현]
  S --> AN[analysis/<br/>턴 응답·기억·추천]
  AN --> LLM[llm/client.py<br/>Claude API]
  S --> DB[(store/db.py<br/>SQLite)]
  S --> FUP[followup/<br/>의존 수준·사후 점검]
  APP --> V[voice/ media/<br/>로컬 STT·장면 추출]
```

| 모듈 | 책임 | 관련 FR |
|---|---|---|
| `app.py` | 화면, 홈 먼저 말 걸기 카드, 기억 화면, 설정 | FR-AUTO-01, FR-MEM-04 |
| `core/session.py` | 턴 처리 순서, 관계 단계, 반응 상태, 기억 꺼내기, 프롬프트 덧붙임 | FR-REL, FR-EXP-01, FR-MEM-01 |
| `safety/crisis.py`, `care_level.py` | 위기 규칙·LLM 판정, 누적 점수, 상담 수준 | FR-SAFE-01, 02 |
| `safety/guard.py` | 금지 표현 검사·재생성·대체 | FR-SAFE-05 |
| `safety/masking.py` | 이름·번호·메일 마스킹 | NFR-PRIV-02 |
| `analysis/structurer.py` | 턴 응답 생성, 감정 단정 위로 첫 문장 지우기 | FR-ID-01, FR-EMO-01 |
| `analysis/memory.py` | 사용자 사실 뽑기, 관련성 점수 | FR-MEM-01, 02 |
| `analysis/mindset.py` | 마인드셋 추천 (보조) | FR-AUX-02 |
| `followup/` | 의존 수준, 사후 점검 예약 (보조) | FR-SAFE-06, FR-AUX-03 |
| `llm/client.py`, `llm/prompts/` | 정체성 시트 + 일 프롬프트, JSON 출력 검증 | FR-ID-01, 02, NFR-MNT-01 |

---

## 3. 턴 처리 흐름

```mermaid
sequenceDiagram
  participant U as 사용자
  participant S as SessionController
  participant C as 위기 감지
  participant R as 턴 응답(LLM)
  participant G as 금지 표현 검사
  U->>S: 글·음성·사진
  S->>S: 마스킹
  S->>C: 규칙 + LLM, 누적 점수
  alt 위기
    C-->>S: 위기 확정
    S-->>U: 도움 안내 (조언·노래 없음)
  else 위기 아님
    S->>R: 시스템 프롬프트 (§4) + 대화
    R-->>S: reply, kind, goal
    S->>G: 검사
    G-->>S: 통과 / 재생성 / 대체
    S-->>U: 응답 + 반응 상태
  end
```

- 위기 감지가 응답보다 먼저 (FR-SAFE-01). 위기면 응답 모델을 부르지 않음
- 대화 기억 뽑기는 응답과 병렬로 돌리고 다음 턴부터 씀

---

## 4. 프롬프트 구성

**시스템 프롬프트 = 정체성 시트 + 일 지시 + 세션이 붙이는 지시. 앞에 올수록 바뀌지 않는 것**

| 순서 | 조각 | 파일·코드 | 바뀌는 때 |
|---|---|---|---|
| 1 | 정체성 시트 | `prompts/persona.md` | 캐릭터 개정 |
| 2 | 이번 일 지시 (턴 응답 흐름) | `prompts/turn_reply.md` | 흐름 개정 |
| 3 | 말투 설정, 관계 단계 지시, 관계 표현 끔 지시 | `session.py` `STAGE_RULE`, `PLAIN_RULE` | 세션마다 |
| 4 | 관련 기억, 약속 확인 지시 | `session.py` `_memory`, `_promise` | 턴마다 |

- 설계 원칙 (2026-12-13 실험에서 얻음)
  - 정체성은 형용사가 아니라 매 답에 보이는 행동 표식(말버릇)으로 씀
  - 공통 일 지시에 캐릭터 고유 장치·예시 문장을 두지 않음. 예시가 시트보다 강하게 작용해 캐릭터를 평평하게 만듦
  - 시트에 예시 문장을 넣으면 다른 질문에도 그대로 베낌. 규칙과 쓸 말 목록으로 씀
  - 내부 지시를 응답에서 말로 드러내지 않게 지시 끝에 명시
- 현재 한계: `turn_reply.md`는 고민 조언 흐름(정황 묻기 → 목표 확인)이 기본이라 하루 이야기에도 목표를 확인하려 함. 컴패니언 대화를 기본으로 하고 고민일 때만 조언 흐름으로 바꾸는 개정이 P5 과제

---

## 5. 상태 규칙

| 상태 | 계산 | 기준값 |
|---|---|---|
| 관계 단계 | 대화 주제 수·사용 날짜 수·완료 점검 수, 30일 공백이면 한 단계 내림 | `config.yaml` `relationship` |
| 반응 상태 5종 | 턴 종류·위기 판정·의료 쟁점으로 규칙 선택, 위기 이력이면 없음 | `session.py` `_mood` |
| 의존 수준 | 최근 7일 대화 수·같은 쟁점 수·추천 수용 비율 | `config.yaml` `dependency` |
| 위기 누적 점수 | 턴 점수 누적, 감쇠, 임계값 | `config.yaml` `crisis_score` |

---

## 6. 데이터

| 테이블 | 내용 |
|---|---|
| `USER_PROFILE` | 소절이 이름, 사용자 호칭, 중시 가치, 사후 점검·원본 저장·기억 설정 |
| `SESSION`, `TURN` | 대화 주제, 턴(마스킹된 글), 위기 점수 |
| `MEMORY_FACT` | 사용자 사실 (출처 세션, 민감 여부) |
| `ANALYSIS`, `OPTION`, `OPTION_FEEDBACK` | 보조 기능: 분석 결과, 추천 항목, 사용자 반응 |
| `FOLLOWUP` | 보조 기능: 사후 점검 예약·결과 |
| `CRISIS_EVENT` | 위기 판정 기록 |

- 저장 위치 `data/sojeol.db` (`SOJEOL_DB`로 바꿈), git 제외

---

## 7. 설정과 실행

- `config.yaml`: 모델(`llm.turn_model` 턴 응답, `llm.model` 분석·추천), 연락처, 관계·의존·위기 기준값, 기억 개수
- 환경 변수: `SOJEOL_DB`, `SOJEOL_PORT`, `SOJEOL_PERSONA`, `SOJEOL_HOST`, `SOJEOL_CERT`, `SOJEOL_KEY`, `ANTHROPIC_API_KEY`(`.env`)
- 실행: `uv run --env-file .env python -m sojeol.app` (기본 7860). 휴대폰은 `mobile/serve_lan.ps1`

---

## 8. 오류 처리

- LLM JSON 출력이 스키마에 맞지 않으면 1회 재요청, 다시 실패하면 오류 안내 문구를 보여 주고 세션은 유지 (`llm/client.py`, `session.py` `_fail_msg`)
- 위기 LLM 판정이 실패하거나 판정 근거가 사용자 글에 없으면 규칙 판정만으로 결정 (`safety/crisis.py`)
- 금지 표현 재위반 시 해당 문장을 안전 문구로 대체

---

## 변경 이력

| 버전 | 일시 | 내용 | 작성자 |
|---|---|---|---|
| v0.1 | 2026-12-14 01:56 | 최초 작성. 아키텍처와 모듈 설계를 한 문서로 | Claude Code |
