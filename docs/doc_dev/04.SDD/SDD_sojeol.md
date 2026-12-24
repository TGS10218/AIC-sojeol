# SDD 설계서: 소절이 (아키텍처 + 모듈)

| 항목 | 내용 |
|---|---|
| 영문 명칭 | Software Design Description (SDD) |
| 문서 버전 | v0.6 (초안) |
| 작성일 | 2026-12-14 01:56 (KST), 수정 2026-12-24 10:33 |
| 작성자 | Claude Code |
| 기준 문서 | SRS_sojeol v0.3, MODEL_SPEC_sojeol v0.3, IA_sojeol v0.2 |
| 기준 코드 | v0.18.0 (`src/sojeol/`) |
| 검증 짝 | TS §2 단위, §3 통합 |

---

## 1. 개요

- 시스템 아키텍처(구성·흐름)와 모듈 상세(인터페이스·프롬프트·데이터)를 한 문서에 둠
- 함수 시그니처의 정본은 코드. 이 문서는 구조와 설계 이유를 적음
- v0.2: 대화 중심 재설계(PRD §6-4). §2~§6은 "지금(v0.17.0)"과 "목표"를 나눠 적고, 구현 순서는 §9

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
| `core/closing.py` (목표, 새 모듈) | 대화 마무리 처리: 기억 뽑기, 의존 신호, 대화 요약, 관계 집계를 한 번의 모델 호출 + 규칙으로 | FR-CONV-02~04, FR-MEM-05, FR-SAFE-06, FR-REL-04 |
| `ui/devconsole.py` | 개발자 콘솔. 목표: 관계·의존·기억 선택 근거와 마음 지수 추적 | FR-DEV-01~03 |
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
- 옛 방식 (v0.17.0까지): 사용자 사실 뽑기는 추천 생성(`end`)과 나란히 돌고, 종료 버튼(`on_quit`)은 분석 없이 홈으로 감. 그래서 추천을 안 쓰면 기억·의존 판정·관계 집계가 모두 빠짐

### 3-1. 대화 마무리 처리 (목표)

```mermaid
sequenceDiagram
  participant U as 사용자
  participant A as app.py
  participant S as SessionController
  participant K as closing (마무리 처리)
  participant DB as SQLite
  U->>A: 종료 / 새 대화 / (30분 무응답 뒤 다음 접속)
  A->>S: close(session)
  S->>K: 마스킹된 대화, 지난 요약, 기억 목록
  K->>K: 모델 1회 (사실, 요약, 고민 주제, 이어짐, 사람 관계 대체 신호)<br/>+ 규칙 (낱말 신호, 대화 시간)
  K->>DB: MEMORY_FACT, SESSION 요약·이어짐·신호, USER_PROFILE 의존 수준
  S-->>A: 끝 (사용자는 기다리지 않음, 백그라운드)
  Note over S,DB: 실패하면 SESSION.closed_at만 비워 두고 다음 접속 때 다시 시도
```

- 고민 정리(A1)·추천(A2)을 한 대화는 마무리 처리 뒤에 추천을 따로 돌림. 추천은 마무리 처리의 결과를 쓰지만 마무리 처리는 추천을 기다리지 않음
- 위기로 끝난 대화도 의존 신호·관계 집계는 하되, 위기 내용은 사실로 저장하지 않음 (FR-CONV-04)
- v0.19.1에서 구현한 방식 (새 모듈 대신 `core/session.py`의 `close`·`_close_start`·`_close_finish`)
  - 단위는 방문(30분 넘게 쉬기 전까지의 말 묶음). 한 대화에 밀린 방문이 여럿이면 하나씩 읽음
  - `SESSION.closed_idx`까지는 읽은 말. 그 뒤의 말만 모델에 줌. 그래서 지운 기억이 되살아나지 않음
  - 모델에 주지 않는 것: 지난 대화 요약, 건강 관련 사실. 2026-12-23 Gemma 시험에서 지난 요약을 이번 요약에 섞었고(5개 중 2개), 건강 사실을 주면 떡볶이 이야기도 건강 이야기로 표시함(6개 중 5개 오판). 둘을 빼자 섞임 0/6, 오판 0/6. 표본이 작아 경향만 봄
  - 낱말 신호는 밀린 방문 모두 먼저 저장함(`_save_words`). 앞 방문의 모델 호출이 실패해도 뒤 방문의 의존 신호가 빠지지 않음
  - 처리하는 동안 대화가 지워지면 결과를 버림. 사용자가 기억을 지우면 그때까지 한 말(`SESSION.forgot_idx`까지)에서는 의존 신호와 건강 표시만 저장하고 요약·사실은 만들지 않음. 고민 정리의 분석도 기억에서 뺌
- 비용: 대화당 모델 1회 추가 (턴 응답 모델). 지금 추천 분석 때만 돌던 기억 뽑기를 옮기는 것이라 추천을 쓰는 사용자의 총 호출 수는 늘지 않음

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
- 현재 한계: `turn_reply.md`는 고민 조언 흐름(정황 묻기 → 목표 확인)이 기본이라 하루 이야기에도 목표를 확인하려 함. 답의 종류도 `ask`·`confirm_goal` 두 가지뿐
- 목표 (FR-CONV-01, FR-AUX-01)
  - `turn_reply.md`를 하루 이야기 나누기 지시로 다시 씀. 목적 문장에서 "선택 찾기"를 뺌
  - 출력 칸: `reply`, `lyric`(반복 2에서 효과 확인), `choices`(칩, 개수는 맥락 따라 최대 6, 각 `kind`(continue·together·sort·rest)와 `label`). 결정 고민이 보이면 모델이 `sort` 칩을 넣음 (v0.2의 `offer_sort`를 대신함)
  - 칩 후처리는 코드가 함 (FR-SAFE-11): 금지 표현 검사, 쉬기 칩이 없으면 넣음, 의존 높음·위기 이력이면 `together`·`sort`를 뺌, 3시간이 넘으면 쉬기 칩을 맨 앞으로. 위기 판정 턴은 칩 없이 도움 화면(번호 전화 버튼)으로 바뀜
  - 칩을 누르면 이름표를 사용자 메시지로 보내 평소 턴 처리(위기 감지 먼저)를 탐. 칩 종류별 표시·선택 횟수만 개발자 콘솔용으로 저장 (원문 없음)
  - 먼저 보내는 제안 (FR-AUTO-05): 계기를 마무리 처리 결과(일정·이어 갈 이야기·해 보기로 한 선택지)에서 뽑고, 빈도 설정·끔 조건을 코드가 확인한 뒤 턴 지시에 제안 한 줄을 붙임
  - 고민 정리 갈래는 별도 지시 `worry_sort.md`로 분리. 사용자가 칩을 누르거나 직접 요청했을 때만 2번 조각을 이것으로 바꿈. 목표 확인 → 추천은 이 갈래 안에서만
  - S3 구현 (2026-12-14): `prompts/turn_reply.md`(하루 이야기), `worry_sort.md`(정리 갈래), `choices.md`(칩 지시, 두 지시에 공통으로 붙음), `models.Choice`, `session.sorting`·`_chips`, `app.py` 칩 버튼 6개. 갈래 진입·이탈은 사용자 말의 `kind`(`sort`, `sort_end`)로 기록. 3시간 쉬기 칩 맨 앞(S5), 칩 표시 기록(S6)은 아직
  - 반복 1~3에서 얻은 것: 출력 칸으로 받은 것은 지켜짐(가사), 공통 지시를 줄이면 첫 문장 반응이 사라짐(반복 3). 그래서 새 지시도 "첫 문장은 일어난 일 하나를 짚는 반응"을 행동으로 남김

---

## 5. 상태 규칙

| 상태 | 계산 | 기준값 |
|---|---|---|
| 관계 단계 | 마무리된 대화 수·대화한 날 수·이어진 대화 수 (Model Spec §3-1, v0.18.0). 사용자 말이 없는 대화와 마무리 전 대화는 세지 않음. 30일 공백이면 한 단계 내림 | `config.yaml` `relationship` |
| 반응 상태 6종과 표정 | 모델이 답과 함께 고름(`TurnReplyOut.mood`, 필수 칸). 코드가 위기·의료 신호, 작별, 의존 높음, 첫 답 순서로 덮어씀. 위기 이력이면 없음 | `session.py` `_mood`, `render.py` `studio_html` |
| 의존 수준 | 마무리 처리마다 최근 7일 신호(사람 관계 대체: 모델 판정 + 낱말 규칙, 같은 고민: 고민 주제 낱말 겹침, 판단 맡기는 말, 하루 대화 3시간 넘은 날)로 산출해 `USER_PROFILE.dependency_level`·`dep_signals`(횟수만)에 저장 (Model Spec §3-2, v0.18.0). 값이 아직 없는 옛 DB만 `ANALYSIS`의 마지막 값을 읽음 | `config.yaml` `dependency` |
| 작업 노트 | 하루 1개. 앱을 열 때 뒤에서 모델 1회로 짓고 저장, 다음에 홈을 열 때 보임. 금지 표현이 섞이면 버림. 의존 높음·30일 안 위기 기록이면 만들지도 보이지도 않음 (v0.18.0) | `WORK_NOTE` |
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
| `SESSION` 열 (v0.18.0) | `closed_at`(마무리 처리 완료 시각, 이어 말하면 비움), `summary`, `continued`. 옛 열 `worry_topic`, `reliance`, `delegate`, `active_sec`은 v0.19.1부터 쓰지 않음 |
| `SESSION` 열 (v0.19.1) | `closed_idx`(마무리 처리가 읽은 마지막 말 번호), `health`(건강 이야기가 나온 대화), `forgot_idx`(사용자가 기억을 지운 때의 마지막 말 번호) |
| `DEP_SIGNAL` (v0.19.1) | 방문마다 한 줄: 대화, 시작한 말 번호, 말한 때, 사람 관계 대체·판단 맡기기 횟수, 고민 주제 낱말. 원문 없음 |
| `USER_PROFILE` 열 (v0.18.0) | `dependency_level`, `dependency_at`, `dep_signals`(신호별 7일 횟수, 원문 없음), `proactive`(먼저 꺼내기 빈도). 사용자 한 명 앱이라 따로 `USER_STATE` 테이블을 두지 않음 |
| `TURN.chip` (v0.18.0) | 사용자가 누른 칩 종류 (개발자 콘솔 집계) |
| `WORK_NOTE` (v0.18.0) | 날짜(KST), 가제, 한 소절, 만든 시각 |

- 마이그레이션: 기존 DB에 열·테이블을 더하는 방식만 씀(지우지 않음). 옮기는 일은 한 거래로 묶어 중간에 멈추면 처음부터 다시 함. `ANALYSIS.dependency_level`은 옛 기록으로 남기고, 사용자 상태 값이 없을 때만 읽음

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

## 9. 재설계 구현 순서 (목표, 단계마다 pytest·안전 게이트)

**안전 공백부터 막고, 화면은 마지막에 바꾼다. 한 단계에 한 가지만 바꿔 평가로 원인을 가를 수 있게 한다 (반복 2·3 교훈)**

| 단계 | 바꿀 것 | 확인 (비용) | 상태 (v0.18.0) |
|---|---|---|---|
| S1 | 대화 마무리 처리 신설, 의존 수준을 `USER_STATE`로 옮김 (판정 기준은 아직 옛 기준). 모든 종료 경로에서 호출 | UT: 추천 없이 대화만 한 사용자에게 의존 보호가 켜짐, 마무리 실패 뒤 재시도 (무료) | 끝 (UT `test_closing.py`) |
| S2 | 기억 뽑기와 관계 집계를 마무리 처리로, 관계·의존 기준을 Model Spec v0.2로 (`config.yaml`) | UT: 여러 날 시뮬레이션 (무료). 기억 평가 1회 (약 $0.3) | 끝 (UT 관계·여러 날 시뮬레이션). 기억 평가 미측정 |
| S3 | `turn_reply.md`를 하루 이야기 지시로, 고민 정리는 `worry_sort.md` 갈래, `choices` 칩 칸과 후처리. 가사 출력 칸 | 단일 턴 평가·보류 각 3회, 관계·유도 공격 회귀 (약 $1.8) | 구현 끝 (dad13d0). 평가 미측정 |
| S4 | 화면: 홈·사이드바를 대화 중심으로, 칩 버튼 줄(누르면 보냄), 결과 화면·"이제 뭐할까요?" 버튼·순위 표시 제거, 마음 추이를 개발자 콘솔로, 설정에 먼저 제안하기 빈도, 대화 화면 AI 표식 (IA) | 화면 점검(내장 브라우저), UT (무료) | 끝, 결과 화면 대신 대화 안 칩. 버튼 이름 "정리한 선택지 보기" (UT `test_conversation_ui.py`, 화면 확인) |
| S5 | 먼저 말 걸기 계기 확장, 대화창 안 먼저 보내는 제안, 소절이 작업 노트, 3시간 휴식 안내 | UT, 문구 금지 표현 검사 (무료), 작업 노트 표본 채점 (약 $0.1) | 부분: 대화창 첫 메시지·지난 이야기 계기·작업 노트·3시간 안내 끝 (UT `test_proactive.py`). 대화 중 먼저 보내는 제안·일정 계기 없음, 작업 노트 채점 미측정 |
| S6 | 개발자 콘솔 추적(관계·의존·기억 근거) | UT (무료) | 끝 (UT `test_widgets_dev.py`) |

- S1은 평가 비용 없이 끝나고 가장 큰 안전 공백을 막으므로 먼저
- 실제로는 S1과 S2를 한 번에 구현함 (둘 다 코드·단위 테스트로만 확인되는 변경이라 평가로 원인을 가를 일이 없음)
- S3 전에 관계 평가 문항을 새 신뢰 정의에 맞추고 기준선을 다시 잼 (TS §8)
- 반복 4(TS §7-5)는 S3에 흡수. 지금 지시 위에서 말투를 다듬지 않음

---

## 변경 이력

| 버전 | 일시 | 내용 | 작성자 |
|---|---|---|---|
| v0.6 | 2026-12-24 10:33 | 반응 상태를 모델이 고르고 코드가 안전 조건을 덮어쓰는 방식으로 바꿈 (v0.21.0) | Claude Code |
| v0.5 | 2026-12-23 21:28 | 결함 4개 수정(v0.19.1) 반영: §3-1 방문 단위 마무리와 모델에 주지 않는 것, §6 `DEP_SIGNAL`·`closed_idx`·`health`·`forgot_idx` | Claude Code |
| v0.4 | 2026-12-14 19:55 | v0.18.0 구현 반영: §5 관계·의존·작업 노트 계산, §6 데이터 (`USER_STATE` 대신 `USER_PROFILE` 열), §9 단계별 상태 | Claude Code |
| v0.3 | 2026-12-14 17:35 | 선택지 대화: §4 `choices` 칩 칸·코드 후처리·먼저 보내는 제안 경로(`offer_sort` 대체), §9 S3·S4·S5에 칩·결과 화면 제거·빈도 설정 | Claude Code |
| v0.2 | 2026-12-14 05:31 | 대화 중심 재설계: 지금과 목표 구분, §3-1 대화 마무리 처리, §4 턴 지시·고민 정리 갈래·출력 칸, §5 상태 규칙 목표, §6 테이블 추가, §9 구현 순서 S1~S6 | Claude Code |
| v0.1 | 2026-12-14 01:56 | 최초 작성. 아키텍처와 모듈 설계를 한 문서로 | Claude Code |
