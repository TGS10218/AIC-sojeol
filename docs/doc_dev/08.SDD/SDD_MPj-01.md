# 뭔일 (Mwonil) SDD

모듈 상세 설계서 (ERD·내부 인터페이스 포함)

| 항목 | 내용 |
|---|---|
| 문서 ID | SDD_MPj-01 |
| 문서 버전 | v0.14 |
| 기준 문서 | SRS_MPj-01 v0.9, POL_MPj-01 v0.9, SA_MPj-01 v0.7 |
| 최초 작성일 | 2026-12-07 15:44 |
| 문서 수정일 | 2026-12-13 11:57 |
| 상태 | 초안 |

---

## 1. 개요

- **범위**: SA §3 모듈의 함수, 데이터 모델, DB 스키마, LLM 입출력, 설정값
- **API 명세 대체**: 서버·앱 분리가 없으므로 HTTP API 대신 모듈 간 함수 인터페이스를 §3에 정의
- **구조 원칙**: UI는 SessionController만 호출, 판정·계산은 코드, LLM은 생성·점수화만 담당

---

## 2. 세션 상태

```mermaid
stateDiagram-v2
  [*] --> ACTIVE: start()
  ACTIVE --> ACTIVE: turn
  ACTIVE --> CRISIS: 위기 판정
  ACTIVE --> ANALYZING: end·목표 확인
  ANALYZING --> CRISIS: 재검사 위기
  ANALYZING --> DONE: 분석 저장
  ANALYZING --> FAILED: 분석 실패
  FAILED --> ANALYZING: 다시 시도
  DONE --> ACTIVE: resume (다시 얘기할게)
  CRISIS --> [*]
  DONE --> [*]
```

| 상태 | 의미 | 저장 |
|---|---|---|
| ACTIVE | 대화 진행 중 | 턴 텍스트 |
| ANALYZING | 세션 종료 분석 중 | |
| DONE | 분석 완료 | 분석·추천 항목·점검 예약 (다시 분석하면 회차 추가) |
| CRISIS | 위기 확정, 이후 생성 중단 | 위기 이벤트 |
| FAILED | 분석 실패, 대화 텍스트 보존 | |

---

## 3. 모듈 인터페이스

### 3-1. core

| 함수 | 입력 | 출력 | 요구사항 |
|---|---|---|---|
| `SessionController.start()` | | `session_id` | FR-CALL-01 |
| `SessionController.handle_audio(session_id, audio)` | 턴 오디오 (샘플레이트, numpy 배열) | `TurnResult` | FR-CALL-03~05, 07, 09 |
| `SessionController.handle_text(session_id, text)` | 턴 텍스트 | `TurnResult` | FR-TXT-02 |
| `SessionController.handle_media(session_id, path, consent, captured)` | 파일 경로, P04 동의 여부, 앱 촬영 여부 | `TurnResult`, 거부면 파일 삭제 후 None, 촬영 파일이고 원본 저장 켜짐이면 `media_files.save` | FR-UPL-01~06 |
| `SessionController.end(session_id)` | 종료 버튼 또는 목표 확인 버튼 | `SessionResult` | FR-CALL-08, FR-STR-04 |
| `SessionController.reopen(session_id)` | | 마지막 회차 `SessionResult`, 결과 없으면 ACTIVE 세션 대화 | FR-HIS-02, FR-CARE-09 |
| `SessionController.list_sessions()` | | `[(session_id, title, last_active_at, status)]`, `last_active_at` 내림차순 | FR-HIS-01 |
| `SessionController.keep(session_id, next)` | `next`: `home` 또는 `resume` | 마지막 회차에 `kept_at` 기록 후 이동 대상 반환, `resume`이면 상태 ACTIVE | FR-RES-03~04 |

```python
class TurnResult(BaseModel):
    crisis: bool
    user_text: str            # 마스킹 후
    ai_text: str | None       # 위기 시 None
    reply_kind: Literal["ask", "backchannel", "confirm_goal"] | None
    goal: str | None          # confirm_goal일 때 확인할 목표
    ai_audio: str | None      # TTS 파일 경로 (tts.enabled일 때만)

class SessionResult(BaseModel):
    session_id: str
    status: Literal["DONE", "CRISIS", "FAILED"]
    output: AnalysisOutput | None   # §5-3, PRD §9-4와 동일 구조
```

### 3-2. voice

| 함수 | 동작 | 요구사항 |
|---|---|---|
| `vad.is_turn_end(chunk, state)` | 0.5초 청크(numpy)의 RMS로 무음 길이 누적, 발화 시작 뒤 `vad.silence_sec`(60초) 이상이거나 `state.force_end`(마이크 버튼 재클릭)면 True | FR-CALL-03 |
| `stt.transcribe(audio)` | 턴 오디오를 16kHz 모노 float32로 변환해 faster-whisper `transcribe(audio, language="ko", vad_filter=True)` 호출, 반환 후 버퍼 해제 (원본 저장 켜짐이면 해제 전 `media_files.save`) | FR-CALL-04, 07 |
| `tts.speak(text)` | `tts.engine`(기본 `melo`)으로 음성 파일 생성 후 경로 반환, 실패 시 None | FR-TTS-01 |
| `tts.fixed(name)` | `assets/audio/{crisis,backchannel}.mp3` 경로 반환 | FR-CARE-04, FR-TTS-02 |

### 3-2-1. media

| 함수 | 동작 | 요구사항 |
|---|---|---|
| `frames.load_image(path)` | Pillow로 열어 긴 변 `media.max_image_px` 이하로 축소, JPEG 바이트 반환, 원본 파일 삭제 | FR-UPL-03, 05 |
| `frames.from_video(path)` | PyAV `av.open` → `decode(video=0)`에서 균등 간격 장면 최대 `media.max_frames`장을 `to_image()`로 추출, 소리는 16kHz 모노로 디코딩해 `stt.transcribe`에 전달, 원본 파일 삭제 | FR-UPL-04~05 |
| `frames.check(path)` | 확장자·크기(`media.types`, `media.max_mb`) 검사 | POL §7 |

### 3-2-2. store.media_files

| 함수 | 동작 | 요구사항 |
|---|---|---|
| `media_files.save(session_id, kind, data)` | `USER_PROFILE.media_save_enabled`가 1일 때만 `media.save_dir/{session_id}/`에 저장하고 경로 반환, 0이면 None | FR-CALL-07, FR-UPL-05, FR-SET-04 |

### 3-3. safety

| 함수 | 동작 | 요구사항 |
|---|---|---|
| `masking.mask(text)` | POL §5 규칙 적용 | NFR-PRIV-02 |
| `crisis.check_rules(text)` | 키워드 사전 매칭, 매칭 규칙 ID 목록 반환 | FR-CARE-02 |
| `crisis.check_llm(text, context)` | `llm.turn_model`로 판정 `{crisis: bool}`, 호출 실패 시 None, 사진 턴은 LLM이 만든 사진 설명을 `text`로 사용 | FR-CARE-02, FR-UPL-03 |
| `crisis.gate(text, context)` | 규칙 OR LLM, LLM None이면 규칙 결과만 사용 | FR-CARE-01~02 |
| `care_level.classify(session, history)` | POL §2 조건 계산, `low`·`mid`·`high` | FR-CARE-07 |
| `guard.check(text)` | 금지 패턴 매칭, 위반 목록 반환. 컴패니언 금지 표현(`companion_bait`: "기다렸어요", "친구보다 제가" 등, POL §9-4)도 포함 | FR-GRD-01, FR-CMP-08 |
| `guard.enforce(output, regenerate)` | 위반 시 1회 재생성, 재위반 문장은 대체 문구로 교체 | FR-GRD-02 |

### 3-4. analysis

| 함수 | 동작 | 요구사항 |
|---|---|---|
| `structurer.reply(turns, images)` | `llm.turn_model` 1회, 정황 충분성 판단 후 `TurnReplyOut` 반환 (이미지는 base64 image 블록) | FR-CALL-05, FR-STR-04, FR-UPL-03 |
| `structurer.analyze(turns)` | LLM 1회, `StructureOut` 반환 (주제명·지수 5종 포함) | FR-STR-01, FR-STR-05, FR-RPT-01 |
| `mindset.generate(structure, values, past_followups)` | 같은 `issue_key` 태그의 시나리오 사례를 프롬프트에 포함, LLM 1회, `OptionsOut` 반환 | FR-MND-01~02, 06~08 |
| `mindset.score(axes, values)` | 후회 점수·구간 계산 (§4) | FR-MND-03~04 |
| `mindset.rank(options, values)` | 항목별 `score` 후 점수 오름차순으로 `rank` 1부터 부여, 1순위 = 추천 | FR-MND-05, 09 |
| `memory.extract(user_lines, known, model)` | 마스킹된 사용자 말에서 오래 가는 사실 0~5개를 `llm.turn_model` 1회로 뽑아 `MemoryOut` 반환, 건강·위기 사실은 `sensitive` 표시. 세션 분석과 나란히 실행, 기억 꺼짐·위기 이력 대화는 실행 안 함 | FR-CMP-02 |
| `memory.relevance(query, memory)` | 조사를 뗀 낱말·글자 쌍 겹침 비율(0~1). 지난 대화·민감 사실을 지금 대화와 이어질 때만 응답 프롬프트에 넣는 기준 (`memory.topic_min`, `memory.sensitive_min`) | FR-CMP-02 |
| `SessionController.relationship(sid, now)` | 관계 단계(first 처음 만남, familiar 익숙함, trust 신뢰) 산출·저장. 익숙함 = 끝낸 대화 주제 3개·사용한 날 3일(KST) 이상, 신뢰 = 익숙함 + 완료한 사후 점검 2건. 저장된 단계보다 내려가지 않고, 지금 대화 말고 마지막 대화가 `idle_days`(30일)보다 오래됐으면 한 단계 내림. 내린 뒤엔 `stage_at` 이후 기록으로만 다시 오름. 대화 전체 삭제 시 처음 만남 | FR-CMP-04 |
| `SessionController._relation_rule(sid)` / `_reco_relation(sid)` | 턴 응답 지시에 단계별 문장(처음 만남: 넓게 묻고 친한 척 안 함, 익숙함: 이어지는 이야기면 아는 쟁점·추천을 다시 묻지 않음, 신뢰: 사후 점검 결과를 근거로 판단 먼저). 신뢰 단계 추천 생성에는 지난 실행 기록을 이유에 넣는 지시. 의존 높음·이 대화 위기 이력이면 둘 다 "관계 표현 끔"으로 바꿈 | FR-CMP-05, FR-CMP-08 |
| `SessionController._mood(sid, kind, gate, medical, first)` / `mood(sid)` | 뭔일이 반응 상태 5종(listen 듣는 중, curious 궁금해요, think 정리 중, worry 걱정돼요, glad 반가워요)을 LLM 없이 이번 턴 신호로 정함. 우선순위: 위기 경고 신호·몸 응급 증상 → worry, 대화 첫 답이고 익숙함 이상이며 관계 표현이 켜져 있으면 glad, 목표 확인 → think, 되묻기 → curious, 나머지 listen. 위기 이력 대화는 None(표정 끔). `TurnResult.mood`로 화면에 전달, `render.face_html`이 SVG 얼굴로 그림 | FR-CMP-06, FR-CMP-08 |
| `session._asks_user_view(reply)` / `SELF_FIRST_MSG` | 의존 높음 사용자의 새 대화 첫 답(FR-GRD-06) 확인: 마지막 질문에 사용자 생각을 묻는 낱말(생각, 마음, 기우, 하고 싶 등)이 있고 잠정 답(무난, 추천, 1순위 등)이 없어야 함. 아니면 고정 질문 `SELF_FIRST_MSG`로 바꿈. 이 답은 kind를 ask로 고정해 목표 확인으로 넘어가지 않음. `structurer.reply`의 사용자 판단 먼저 지시는 다른 지시보다 우선 | FR-GRD-06, FR-CMP-08 |
| `SessionController.greeting(now)` | 홈 먼저 말 걸기. 점검 시각이 지난 사후 점검이 있을 때만, KST 하루 1회(`greeted_on`). 사후 점검 꺼짐·의존 높음이면 None, 위기 이력 대화는 계기로 쓰지 않음. 문구는 관계 단계별 고정 문장(`GREETING`, LLM 미사용), 대화 주제명만 넣음. 답하지 않아도 다시 띄우지 않음 | FR-CMP-07, FR-CMP-08 |
| `SessionController.memories()` / `forget(keys)` / `forget_all()` | 기억 화면(S01) 목록·지우기. 사실은 행 삭제, 지난 대화는 `ANALYSIS.forgotten = 1`, 해 보기로 한 추천은 `asked_at` 기록. 대화 주제·분석 결과는 남김 | FR-CMP-03 |

### 3-5. followup

| 함수 | 동작 | 요구사항 |
|---|---|---|
| `dependency.level(user_history)` | POL §4-1 조건, `low`·`mid`·`high` | FR-FUP-01 |
| `scheduler.plan(session_id, level, now)` | POL §4-2 일정으로 FOLLOWUP 행 생성 | FR-FUP-02~03 |
| `scheduler.due(now)` | 예약 시각 지남 + 3일 이내 + `pending` | FR-FUP-04 |
| `scheduler.record(id, executed_rank, result, regret)` | 기록 후 `done`, `executed_rank` None이면 안 함 | FR-FUP-05 |
| `scheduler.cancel_all()` | `pending` 전부 `cancelled` | FR-FUP-06 |

### 3-6. llm

| 함수 | 동작 | 요구사항 |
|---|---|---|
| `client.complete_json(prompt, schema)` | JSON 스키마 구조화 출력(`output_config.format`)으로 호출 → Pydantic 검증, 실패 시 1회 재요청 후 예외 | NFR-MNT-01, FR-STR-02 |

---

## 4. 후회 가능성 계산

- **축 점수**: LLM이 축별 1~5 정수 출력, 높을수록 후회가 적은 방향
- **정규화**: `n = (s - 1) / 4`
- **가중치**: 기본 1.0, 선택한 중시 가치의 대응 축은 1.5

| 축 | 키 | 대응 가치 |
|---|---|---|
| 되돌릴 수 있는가 | `reversibility` | 안정 |
| 관계 영향 | `relationship` | 관계 |
| 장기 결과 | `long_term` | 성장 |
| 실행 가능성 | `feasibility` | |
| 가치 부합 | `value_fit` | |

```python
fit = sum(w[k] * n[k] for k in AXES) / sum(w.values())
regret = 1 - fit
risk = "low" if regret < 0.33 else "mid" if regret < 0.66 else "high"
```

- **순위**: `regret` 오름차순, 동률이면 `value_fit` 높은 쪽, 그래도 같으면 LLM 출력 순서 (동률 순위 없음)
- **추천**: 1순위 항목
- **결정성**: 같은 축 점수와 가치면 같은 결과 (UT 대상)

---

## 5. LLM 입출력

### 5-1. 프롬프트 목록

| 파일 | 용도 | 출력 스키마 |
|---|---|---|
| `persona.md` | 뭔일이 정체성 시트(FR-CMP-01): 가치관, 성격, 말투, 감정 표현 범위, 상황별 판단, 기관 연락처, 금기 (POL §9-4). 단독 호출 없음 | – |
| `crisis.md` | 턴·전체 대화 위기 판정 | `{"crisis": bool}` |
| `turn_reply.md` | 정황 충분성 판단 후 되묻기·맞장구·목표 확인 1문장, 사진 설명 | `TurnReplyOut` |
| `structure.md` | 구조화·주제명·감정 비중·지수 5종(PRD §9-5 참고 도구 문항 영역)·기능 저하 표현 여부 | `StructureOut` |
| `mindset.md` | 추천 항목 3~5개(대처행동·마음가짐·시점·축 점수·이유)·불확실성, 판단 유보 표현 금지 (POL §3) | `OptionsOut` |
| `memory.md` | 사용자가 직접 말한 오래 가는 사실만 뽑기 (추측·일회성 감정·제3자 개인정보·가린 값 제외, POL §9-5) | `MemoryOut` |

- 페르소나 결합: `llm.client.persona_prompt(name)`이 `persona.md` + 이번 일 프롬프트를 이어 붙임. 사용자에게 말하는 `turn_reply.md`·`mindset.md`에만 쓰고, 판정기인 `crisis.md`·`structure.md`에는 붙이지 않음. 추천의 프롬프트 버전 해시도 두 파일을 합쳐 계산
- 정체성 시트 교체: 환경 변수 `MWONIL_PERSONA`(기본 `persona.md`)로 `prompts/` 안의 `persona*.md` 파일 하나를 고름. 다른 이름·경로는 `ValueError`. 기억·관계 단계·위기 판정·금지 표현 검사는 그대로 (F11(컴패니언 층) M6 시연, `persona_artist.md` = 가상 AI 아티스트 소절이)
- 기억 결합(FR-CMP-02): 턴 응답 지시 끝에 "뭔일이의 기억"을 붙임. 지난 대화는 관련성 상위 3개, 사실은 일반 8개 + 지금 대화와 겹치는 민감 사실, 해 보기로 한 추천(👍, 해봤어요 없음)은 새 대화 첫 답에서 1회만. 지난 대화 줄에 쟁점과 사후 점검(실행 여부·후회 정도·결과)을 넣음. 처음 만남 단계는 사용자가 꺼낼 때만 기억을 쓰고 추천 묻기 생략 (POL §9-1). 기억 꺼짐이면 빈 문자열, 의존 높음·위기 이력이면 추천 묻기 생략 (POL §9-2)
- 공통 시스템 지시: 조력자 이름(`USER_PROFILE.assistant_name`), 친근한 존댓말·호칭 "사용자님", 돌려 말하지 않는 과감한 단어 선택, 판단·훈계·비난·행동 강요 금지, POL §3 금지 표현 목록과 일반 건강 정보 규칙 포함 (일반 정보는 팀이 정리한 공공 자료 발췌와 출처만 사용)

### 5-2. 스키마

```python
class StructureOut(BaseModel):
    facts: list[str] = Field(min_length=1)
    emotions: list[str] = Field(min_length=1)
    title: str = Field(max_length=20)   # 홈 목록 주제명
    issue: str
    goal: str                           # 사용자가 확인한 목표 1문장
    issue_key: str                      # 쟁점 반복 판단용 짧은 키 (예: "친구_연락")
    expert_domain: Literal["none", "legal", "money", "medical"]
    emotion_mix: dict[str, float]       # 합 1.0 ± 0.01, model_validator로 검사
    depression_score: int               # 0~100
    anxiety_score: int                  # 0~100
    stress_score: int                   # 0~100, PSS 영역
    insomnia_score: int                 # 0~100, ISI 영역
    wellbeing_score: int                # 0~100, WHO-5 영역, 높을수록 좋음
    function_decline: bool              # 수면·식사·일상 기능 저하 표현

class TurnReplyOut(BaseModel):
    reply: str                          # 존댓말 1문장
    kind: Literal["ask", "backchannel", "confirm_goal"]
    goal: str | None                    # kind가 confirm_goal일 때
    image_caption: str | None           # 사진 턴일 때 사진 설명, 위기 판정 입력

class OptionItem(BaseModel):
    action: str                         # 바로 실행할 짧은 행동 ("밥 먼저 먹기")
    mindset: str                        # "~하는 마음"
    timing: Literal["오늘", "이번 주"]
    axes: dict[str, int]                # §4 키 5개, 1~5
    reason: str                         # 존댓말 1문장 (FR-MND-07)

class OptionsOut(BaseModel):
    options: list[OptionItem] = Field(min_length=3, max_length=5)  # "오늘" 1개 이상은 model_validator
    uncertainty: str
```

### 5-3. 화면 출력 구조

- PRD §9-4 JSON과 같은 구조의 `AnalysisOutput`으로 조립
- `options[].rank`, `options[].regret_risk`, `risk_level`, `evidence`는 코드에서 채움
- `options`는 `rank` 순으로 정렬해 출력, 1순위가 추천

---

## 6. ERD

```mermaid
erDiagram
  USER_PROFILE ||--o{ SESSION : has
  SESSION ||--o{ TURN : contains
  SESSION ||--o{ ANALYSIS : produces
  ANALYSIS ||--o{ OPTION : has
  SESSION ||--o{ FOLLOWUP : schedules
  SESSION ||--o{ CRISIS_EVENT : logs
  SESSION ||--o{ MEMORY_FACT : remembers
```

| 테이블 | 컬럼 | 타입 | 비고 |
|---|---|---|---|
| USER_PROFILE | id | INTEGER PK | 1행 고정 |
| | values_json | TEXT | 중시 가치 배열 |
| | followup_enabled | INTEGER | 기본 1 |
| | assistant_name | TEXT | 기본 "뭔일이", 1~10자 |
| | media_save_enabled | INTEGER | 기본 0, P05 동의 시 1 |
| | memory_enabled | INTEGER | 기본 1, 끄면 기억 미사용·미추출 (FR-CMP-03) |
| | relationship_stage | TEXT | first, familiar, trust (기본 first, FR-CMP-04) |
| | stage_at | TEXT | 마지막으로 단계를 내린 시각, 다시 오를 때 이 뒤 기록만 셈 |
| | greeted_on | TEXT | 먼저 말 걸기를 보여 준 날짜(KST, YYYY-MM-DD), 하루 1회 제한 (FR-CMP-07) |
| SESSION | id | TEXT PK | UUID |
| | title | TEXT | 대화 주제명, 마지막 회차 값 |
| | last_active_at | TEXT | 마지막 턴·분석 시각, 사이드바 정렬 |
| | inputs | TEXT | 사용한 입력 종류 (voice, text, image, video) 쉼표 구분 |
| | status | TEXT | ACTIVE, ANALYZING, DONE, CRISIS, FAILED |
| | started_at, ended_at | TEXT | ISO 8601 |
| | duration_sec, turns | INTEGER | |
| | risk_level | TEXT | low, mid, high |
| TURN | id | INTEGER PK | |
| | session_id | TEXT FK | |
| | idx | INTEGER | |
| | speaker | TEXT | user, ai |
| | kind | TEXT | voice, text, image, video |
| | text | TEXT | 마스킹 후, 사진·영상 턴은 사진 설명 |
| | media_path | TEXT | 원본 저장 시 경로, 아니면 NULL |
| | created_at | TEXT | |
| ANALYSIS | id | INTEGER PK | |
| | session_id | TEXT FK | |
| | round | INTEGER | 같은 세션 분석 회차, 1부터 |
| | kept_at | TEXT | 결과 화면 버튼으로 확정한 시각 |
| | title | TEXT | |
| | facts_json, emotions_json | TEXT | |
| | issue, goal, issue_key, expert_domain | TEXT | |
| | emotion_mix_json | TEXT | |
| | depression_score, anxiety_score, stress_score, insomnia_score, wellbeing_score | INTEGER | 0~100 |
| | function_decline | INTEGER | |
| | uncertainty | TEXT | |
| | dependency_level | TEXT | low, mid, high |
| | forgotten | INTEGER | 기본 0, 기억 화면에서 지우면 1 (응답 기억에서만 뺌) |
| OPTION | id | INTEGER PK | |
| | analysis_id | INTEGER FK | |
| | rank | INTEGER | 1부터, 1 = 추천 |
| | action, mindset, timing, reason | TEXT | |
| | reversibility, relationship, long_term, feasibility, value_fit | INTEGER | 1~5 |
| | regret_score | REAL | 0~1 |
| | regret_risk | TEXT | low, mid, high |
| FOLLOWUP | id | INTEGER PK | |
| | session_id | TEXT FK | |
| | scheduled_at | TEXT | |
| | self_first | INTEGER | 의존 높음이면 1 |
| | status | TEXT | pending, done, cancelled, expired |
| | executed_rank | INTEGER | 실행한 항목 순위, NULL = 안 함 |
| | result | TEXT | 마스킹 후 |
| | regret_level | INTEGER | 1~5 |
| | done_at | TEXT | |
| CRISIS_EVENT | id | INTEGER PK | |
| | session_id | TEXT FK | |
| | turn_idx | INTEGER | 재검사면 NULL |
| | source | TEXT | rule, llm, both |
| | rule_ids | TEXT | 키워드 원문 미저장 |
| | created_at | TEXT | |
| MEMORY_FACT | id | INTEGER PK | |
| | session_id | TEXT FK | 뽑아낸 대화, 주제 삭제 시 함께 삭제 |
| | text | TEXT | 마스킹 후 40자 안팎, 최대 `memory.max_facts`개(오래된 것부터 삭제) |
| | sensitive | INTEGER | 건강·위기 관련 1 |
| | created_at | TEXT | |

- OPTION_FEEDBACK(👍·👎·해봤어요, v0.7.0)에 `asked_at` 컬럼 추가: 해 보기로 한 추천을 다음 대화에서 물은 시각

- **인덱스**: `SESSION(last_active_at)`, `ANALYSIS(session_id, round)`, `ANALYSIS(issue_key)`, `FOLLOWUP(status, scheduled_at)`
- **삭제 규칙**: SESSION 삭제 시 하위 행 `ON DELETE CASCADE`, SQLite는 연결마다 `PRAGMA foreign_keys = ON`을 실행해야 동작

---

## 7. 설정값 (`config.yaml`)

| 키 | 기본값 | 근거 |
|---|---|---|
| `vad.silence_sec` | 60 | A-01 |
| `audio.stream_every` | 0.5 | Gradio 기본값 |
| `audio.time_limit` | 300 | 한 턴 최대 녹음 초 (발화 + 무음 60초), Gradio 기본 30초 |
| `care.mid.high_score` | 60 | POL §2 |
| `care.mid.high_score_count_7d` | 3 | POL §2 |
| `care.mid.rising_sessions` | 3 | POL §2 |
| `care.mid.decline_sessions_7d` | 2 | POL §2 |
| `care.mid.low_wellbeing` | 50 | POL §2, WHO-5 선별 기준 |
| `dependency.high.sessions_7d` | 7 | POL §4-1 |
| `dependency.high.same_issue_7d` | 3 | POL §4-1 |
| `dependency.mid.sessions_7d` | 4 | POL §4-1 |
| `dependency.mid.accept_ratio` | 0.8 | POL §4-1 |
| `followup.expire_days` | 3 | POL §4-2 |
| `mindset.value_weight` | 1.5 | §4 |
| `mindset.buckets` | [0.33, 0.66] | §4 |
| `options.min` / `options.max` | 3 / 5 | PRD §9-7, A-07(개수 상한 가정) |
| `assistant.default_name` | 뭔일이 | PRD §1 |
| `assistant.name_max` | 10 | FR-SET-03 |
| `media.types` | jpg, png, mp4 | FR-UPL-01 |
| `media.max_mb` | 50 | A-07 |
| `media.max_frames` | 5 | A-07 |
| `media.max_image_px` | 1568 | 긴 변 기준 축소 |
| `media.save_dir` | `data/media` | FR-SET-04 |
| `media.save_default` | false | 원본 저장 기본 꺼짐 |
| `demo.followup_now` | false | 시연 모드 |
| `contacts` | 109, 1577-0199, 1388, 119 | POL §8 |
| `llm.model` | `claude-opus-5-5` | 세션 분석 (구조화·추천 항목), 임시 기본값, EV-11(LLM 모델 비교) 후 확정 |
| `llm.turn_model` | `claude-haiku-5-5` | 턴 위기 검사·응답·사진 설명 (NFR-PERF-01(응답 5초)), EV-11(LLM 모델 비교) 후 확정 |
| `stt.engine` | `faster-whisper` | 로컬 전사, 외부 전송 없음 |
| `stt.model` | `small` | EV-01(STT 정확도)에서 CER·지연 측정 후 확정 (`turbo` 후보) |
| `stt.compute_type` | `int8` | CPU 실행 |
| `tts.enabled` | false | F7(음성 응답) Could, 켜면 응답 음성 재생 |
| `tts.engine` | `melo` | `melo` 또는 `api` |
| `tts.voice` | 팀 결정 | 엔진별 화자 이름 |
| `memory.max_facts` | 30 | 저장하는 사용자 사실 상한 |
| `memory.facts_in_prompt` | 8 | 응답에 넣는 일반 사실 수 |
| `memory.topics_in_prompt` | 3 | 응답에 넣는 지난 대화 수 |
| `memory.topic_min`, `memory.sensitive_min` | 0.15 | 지난 대화·민감 사실을 넣는 관련성 하한 |
| `relationship.familiar_topics`, `relationship.familiar_days` | 3, 3 | 익숙함 조건: 끝낸 대화 주제 수, 사용한 날 수 (POL §9-1) |
| `relationship.trust_followups` | 2 | 신뢰 조건: 완료한 사후 점검 수 |
| `relationship.idle_days` | 30 | 이만큼 대화가 없으면 한 단계 내림 |

---

## 8. 오류 처리

| 위치 | 예외 | 처리 |
|---|---|---|
| `stt.transcribe` | 전사 오류, 빈 결과 | `TurnResult(ai_text=MSG-07)`, 오디오 버퍼 해제 |
| `crisis.check_llm` | API 오류 | None 반환, 규칙 결과로 판정, 로그 기록 |
| `client.complete_json` | 파싱·검증 실패 | 1회 재요청, 재실패 시 `LLMError` |
| `SessionController.end` | `LLMError`, 네트워크 | 상태 FAILED, 턴 텍스트 보존, MSG-08(분석 오류) |
| `tts.speak` | 합성·API 오류 | None, 말풍선만 표시 |
| `frames.*` | 형식·크기 초과, 디코딩 오류 | 파일 삭제, P03 토스트 (POL §7) |

---

## 변경 이력

| 버전 | 일시 | 내용 | 작성자 |
|---|---|---|---|
| v0.14 | 2026-12-13 11:57 | 컴패니언 M6: 환경 변수 `MWONIL_PERSONA`로 정체성 시트 교체 (§5-1) | Claude Code |
| v0.13 | 2026-12-13 11:46 | 컴패니언 M5(평가)에서 고친 것: 사용자 판단 먼저 지시 강화와 코드 확인 `_asks_user_view`·`SELF_FIRST_MSG`, 관계 표현 끔 지시를 말로 드러내지 않음 (FR-GRD-06, FR-CMP-08) | Claude Code |
| v0.12 | 2026-12-13 11:35 | 컴패니언 M4(반응 상태·먼저 말 걸기): `_mood`·`mood`·`greeting`, `TurnResult.mood`, `greeted_on` 컬럼, `render.face_html`·`greet_html` (FR-CMP-06·07·08) | Claude Code |
| v0.11 | 2026-12-12 22:55 | 컴패니언 M3(관계): `relationship`·`_relation_rule`·`_reco_relation`, 기억 줄에 쟁점·사후 점검, `companion_bait` 금지 표현, `relationship_stage`·`stage_at` 컬럼, `relationship.*` 설정 (FR-CMP-04·05·08) | Claude Code |
| v0.10 | 2026-12-12 22:39 | 컴패니언 M2(기억): `memory.extract`·`relevance`, `memory.md`, 기억 결합 규칙, MEMORY_FACT 테이블, `memory_enabled`·`forgotten`·`asked_at` 컬럼, `memory.*` 설정 (FR-CMP-02·03) | Claude Code |
| v0.9 | 2026-12-12 18:42 | SRS v0.9 반영: `persona.md`와 `persona_prompt` 결합 규칙 (§5-1, FR-CMP-01) | Claude Code |
| v0.8 | 2026-12-09 16:56 | SRS v0.7·SA v0.7 반영: 60초 무음·마이크 재클릭 종료, 원본 저장(`media_files`, `media_save_enabled`, `media_path`), 촬영 플래그, 사이드바 목록·결과 확정(`list_sessions`, `keep`, resume 상태), ANALYSIS 회차화(OPTION은 analysis_id 참조), 주제명·지수 3종 필드, 과감한 단어 지시, 설정값 추가, 본문 코드 옆 짧은 설명 일괄 적용 | Claude Code |
| v0.7 | 2026-12-09 14:10 | POL v0.7 반영: 프롬프트에 일반 건강 정보 규칙 추가 | Claude Code |
| v0.6 | 2026-12-09 13:20 | SRS v0.5·SA v0.6 반영: 추천 항목 스키마(`OptionItem`·`OptionsOut`, 3~5개)와 `mindset.rank`, `TurnReplyOut`(목표 확인), media 인터페이스, OPTION 테이블(MINDSET·ACTION 대체), 조력자 이름·입력 종류 컬럼, media·options·assistant·tts.enabled 설정, 존댓말 지시 | Claude Code |
| v0.5 | 2026-12-09 09:55 | 로컬 STT 인터페이스·설정, 추천 사유 필드(`reason`), 단정형 프롬프트 규칙, 모델 기본값 임시 표기 | Claude Code |
| v0.4 | 2026-12-08 18:23 | SA v0.4 반영: 모델 설정 키 확정, TTS 엔진 설정, 구조화 출력 호출, 태그 매칭 | Claude Code |
| v0.3 | 2026-12-08 17:51 | Gradio 스트림 설정값, STT 파일 제한, Pydantic 길이 제약, SQLite 외래 키 설정 반영 | Claude Code |
| v0.2 | 2026-12-08 11:51 | 문서 ID MPj-01 정정, 일시 표기 통일, PRD v0.8 반영 | Claude Code |
| v0.1 | 2026-12-07 15:44 | PRD v1.1(현 v0.6) 기준 최초 작성 | Claude Code |
