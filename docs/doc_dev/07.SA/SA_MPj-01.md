# 뭔일 (Mwonil) SA

시스템 아키텍처 설계서

| 항목 | 내용 |
|---|---|
| 문서 ID | SA_MPj-01 |
| 문서 버전 | v0.7 |
| 기준 문서 | PRD_MPj-01 v0.14, SRS_MPj-01 v0.7, POL_MPj-01 v0.8 |
| 최초 작성일 | 2026-12-07 15:43 |
| 문서 수정일 | 2026-12-09 16:56 |
| 상태 | 초안 |

---

## 1. 개요

- **형태**: 로컬 PC에서 실행하는 단일 Python 프로세스 (Gradio 웹 UI + 분석 모듈 + SQLite)
- **외부 연동**: LLM API(Claude) 1종, STT(faster-whisper)·TTS(MeloTTS)는 로컬 실행으로 음성은 외부 전송 없음
- **외부로 나가는 데이터**: 마스킹된 텍스트, 사용자가 P04(전송 동의)에서 동의한 사진·영상 장면
- **서버·앱 분리 없음**: 모바일 클라이언트, 백엔드 서버, 캐시, 푸시 서버를 두지 않음
- **설계 원칙**: 매 턴 위기 감지 우선, 판정은 코드로 확정, LLM 출력은 스키마 검증

---

## 2. 전체 구성

```mermaid
flowchart LR
  subgraph PC[로컬 PC]
    BR[Chrome<br/>마이크·카메라·파일·화면] <--> UI[Gradio UI]
    UI <--> CTL[SessionController]
    CTL --> VOICE[voice<br/>VAD·STT·TTS]
    CTL --> MEDIA[media<br/>사진·영상 장면 추출]
    CTL --> SAFE[safety<br/>위기·수준·가드·마스킹]
    CTL --> ANA[analysis<br/>구조화·지수·마인드셋]
    CTL --> FUP[followup<br/>의존·점검]
    CTL --> DB[(SQLite)]
    CTL --> MF[data/media<br/>원본 저장 켜짐 시]
    VOICE --> STT[faster-whisper<br/>로컬 STT]
    VOICE --> TTS[MeloTTS<br/>로컬 TTS]
    CFG[config.yaml<br/>.env]
  end
  SAFE <--> LLM[LLM API]
  ANA <--> LLM
  MEDIA --> SAFE
```

| 계층 | 구성 | 기술 |
|---|---|---|
| 표현 | Gradio Blocks, 사이드바(`gr.Sidebar`, 접기 가능), 대화 화면 1개(말풍선·마이크·첨부·촬영), 마이크 스트리밍(`gr.Audio` `streaming`, 0.5초 단위 전송), 촬영(`gr.Image`·`gr.Video`의 `sources=["webcam"]`), Plotly 그래프 | Gradio, Plotly |
| 제어 | 세션 상태, 턴 처리, 정황 충분성·목표 확인, 세션 종료 분석 순서 | Python |
| 미디어 | 사진 크기 조정, 영상 장면 추출, 영상 속 소리 분리 | PyAV, Pillow |
| 분석 | 구조화, 멘탈 스테이터스 지수, 추천 항목 생성·후회 계산·순위, 유사 사례 태그 매칭 | Claude API 구조화 출력·이미지 입력, Pydantic |
| 안전 | 위기 이중 감지, 상담 수준, 출력 가드, 마스킹 | 규칙 + LLM |
| 저장 | 세션·분석 결과(여러 건)·점검·설정, 원본 파일(동의 시) | SQLite, 로컬 폴더 |

---

## 3. 모듈 구성

```text
src/mwonil/
├── app.py                 # Gradio 진입점, 화면 조립
├── ui/                    # 화면별 Blocks (sidebar, home, chat, status, mindset, trend, followup, settings, help)
├── core/
│   ├── session.py         # SessionController
│   └── models.py          # Pydantic 데이터 모델
├── voice/
│   ├── vad.py             # 무음 기반 턴 종료 감지
│   ├── stt.py             # faster-whisper 로컬 전사, 음성은 메모리에서만 처리
│   └── tts.py             # MeloTTS 음성 합성, 고정 안내 음성 재생
├── media/
│   └── frames.py          # 사진 크기 조정, 영상 장면 추출·소리 분리 (원본은 메모리에서만 처리)
├── safety/
│   ├── masking.py         # 식별 정보 마스킹
│   ├── crisis.py          # CrisisGate (규칙 + LLM)
│   ├── care_level.py      # 상담 수준 판별
│   └── guard.py           # 금지 표현 검사·대체
├── analysis/
│   ├── structurer.py      # 사실·감정·쟁점, 감정 비중, 지수
│   └── mindset.py         # 추천 항목 생성, 후회 계산, 순위 부여
├── followup/
│   ├── dependency.py      # 의존 수준
│   └── scheduler.py       # 점검 예약·조회·취소
├── llm/
│   ├── client.py          # LLM 호출, 재시도, JSON 검증
│   └── prompts/           # 프롬프트 파일
├── store/
│   ├── db.py              # SQLite 접근
│   └── media_files.py     # 원본 저장 켜짐 시 data/media/ 저장
└── config.py              # config.yaml, .env 로드
```

- 모듈 상세(함수, 스키마, 테이블)는 SDD_MPj-01

---

## 4. 처리 흐름

### 4-1. 대화 턴

```mermaid
sequenceDiagram
  participant U as 사용자
  participant UI as Gradio UI
  participant C as SessionController
  participant V as voice
  participant S as safety
  participant L as LLM API
  U->>UI: 발화 (글·사진이면 바로 C로)
  UI->>V: 오디오 스트림
  V->>V: 무음 60초 또는 마이크 버튼 재클릭 감지
  V->>C: 턴 오디오
  C->>V: STT
  V-->>C: 텍스트 (원본 저장 꺼짐이면 원본 음성 삭제)
  C->>S: 마스킹 (사진은 LLM 설명 텍스트도 검사 대상)
  par 위기 판정
    C->>S: 규칙 검사 + LLM 위기 판정
  and 응답 준비
    C->>L: 응답 생성 (정황 충분성 판단 → 되묻기 또는 목표 확인)
  end
  alt 위기
    C->>UI: 위기 안내 + E01 전환 (응답 폐기)
  else 정상
    C->>S: 출력 가드
    C->>UI: 말풍선 (F7 켜짐이면 TTS 재생)
  end
```

- 응답 생성은 위기 판정과 병렬 실행, 위기 판정 완료 전에는 화면에 내보내지 않음
- 글 턴은 STT 단계만 생략하고 같은 흐름
- 사진 턴: P04 동의 → `media`가 크기 조정 → LLM 이미지 입력으로 설명·응답 생성 → 설명 텍스트를 위기 판정, 원본은 메모리에서 폐기
- 영상 턴: P04 동의 → PyAV로 장면 최대 5장 추출해 사진 턴으로 처리, 소리는 로컬 STT로 글 턴 처리
- 응답이 목표 확인이면 UI가 "네, 분석해 주세요" 버튼을 표시, 선택 시 세션 종료 분석 시작
- Gradio에는 발화 종료 감지 기능이 없어 `voice.vad`가 0.5초 청크마다 무음 길이를 누적해 판단
- 턴이 끝나면 녹음을 멈추고, 응답 표시 직후 다시 시작 (F7(음성 응답) 켜짐이면 음성 재생이 끝난 뒤)
- Gradio 스트림 시간 제한 기본값은 30초라 긴 발화가 잘림, `time_limit`을 무음 기준(60초)보다 넉넉하게 설정값으로 늘림
- 사진·영상 촬영 턴: 카메라 권한 허락 시 웹캠으로 촬영, 이후 사진·영상 턴과 같음, 원본 저장 켜짐이면 `store.media_files`가 저장
- 위기 판정 비용: 규칙 검사는 토큰을 쓰지 않음, LLM 판정은 그 턴의 새 텍스트만 경량 모델(`claude-haiku-5-5`)로 보내 전체 대화를 매번 다시 보내지 않음

### 4-2. 세션 종료 분석

```mermaid
flowchart TD
  A[종료·목표 확인] --> B[전체 대화 위기 재검사]
  B -- 위기 --> E[E01, 추천 생성 안 함]
  B -- 정상 --> C[구조화·목표·감정 비중·지수<br/>LLM 1회]
  C --> D[상담 수준 판별<br/>코드]
  C -.-> TT[주제명 title<br/>같은 호출]
  D --> F[추천 항목 3~5개·축 점수<br/>LLM 1회]
  F --> G[후회 가능성 계산·순위<br/>코드]
  G --> H[출력 가드]
  H --> I[저장]
  I --> J{점검 켜짐}
  J -- 예 --> K[의존 수준 → 점검 예약]
  J -- 아니오 --> R[R02 표시<br/>R01과 전환]
  K --> R
```

- 세션당 LLM 호출: 턴마다 2회(위기 판정, 응답), 종료 후 3회(재검사, 구조화, 추천 항목)
- "좀 달라. 다시 얘기할게"로 같은 세션을 다시 분석하면 종료 후 3회를 다시 호출하고 결과를 새로 추가 저장

---

## 5. 외부 연동

| 대상 | 용도 | 실패 시 |
|---|---|---|
| LLM API (Claude) | 위기 판정, 되묻기·목표 확인, 사진 설명, 구조화, 추천 항목 | 위기 판정은 규칙만으로 진행, 그 외 1회 재시도 후 오류 안내 |
| STT (faster-whisper, 로컬) | 턴 음성 → 텍스트, 외부 전송 없음 | 같은 턴 재시도 안내 |
| TTS (MeloTTS, 로컬, F7 Could) | 응답 음성, `tts.engine`으로 제공사 API 교체 가능 | 말풍선만 표시 |
| 고정 음성 파일 | 위기 안내 | 로컬 파일, 외부 호출 없음 |

- 제공사·모델명은 `config.yaml`에서 선택, 코드에 직접 쓰지 않음
- LLM 모델 기본값: 세션 분석 `claude-opus-5-5`, 턴 위기 검사·되묻기 `claude-haiku-5-5` (임시, MVP에서 EV-11(LLM 모델 비교)로 확정)
- STT API(`whisper-1`)는 음성 외부 전송 문제로 기본 구성에서 제외, 쓰더라도 2027-02-26 종료 전 가상·낭독 음성에 한정
- OpenAI TTS 모델은 2027-01-06 종료 예정이라 제외

---

## 6. 실행·배포

| 항목 | 내용 |
|---|---|
| 실행 | `python -m mwonil.app` 후 Chrome에서 `http://localhost:7860` |
| 설정 | `config.yaml` (임계값, 가중치, 모델, 연락처), `.env` (API 키) |
| 데이터 | `data/mwonil.db`, 음성·사진·영상은 기본적으로 메모리에서만 처리 (Gradio 업로드 임시 파일은 분석 직후 삭제), 원본 저장 켜짐이면 음성 녹음과 촬영 파일만 `data/media/`에 저장 |
| 모델 파일 | STT·TTS 모델 가중치는 시연 전에 미리 내려받아 오프라인 동작 확인 |
| 의존성 | `requirements.txt` 고정 버전 |
| 시연 | 발표 PC 로컬 실행, 시연 모드로 사후 점검 예약 시각 즉시 도래 |

---

## 7. 확장 시 고려 (실서비스 단계)

- 실시간 양방향 음성 대화는 PRD v0.11에서 범위 제외, 재도입 시 별도 음성 서버 필요
- 사진 속 얼굴·번호판 로컬 흐림 처리로 외부 전송 축소
- 다중 사용자 시 서버·DB 분리, 인증, 푸시 서버 추가
- 온디바이스 위기 감지로 외부 전송 축소

---

## 변경 이력

| 버전 | 일시 | 내용 | 작성자 |
|---|---|---|---|
| v0.7 | 2026-12-09 16:56 | PRD v0.14 반영: 사이드바(`gr.Sidebar`), 웹캠 촬영, 원본 저장 모듈(`store.media_files`), 60초 무음, 위기 판정 비용 설명, 분석 후 R02 표시·재분석 결과 추가 저장, ui summary를 status로 변경, 본문 코드 옆 짧은 설명 일괄 적용 | Claude Code |
| v0.6 | 2026-12-09 13:20 | PRD v0.12 반영: 대화 화면 통합, media 모듈(사진·영상 장면 추출), 정황 충분성·목표 확인 흐름, 추천 항목 순위 계산, TTS Could, F10 삭제 | Claude Code |
| v0.5 | 2026-12-09 09:55 | STT를 로컬 faster-whisper로 변경, 외부 연동 LLM 1종, 모델 기본값 임시 표기 | Claude Code |
| v0.4 | 2026-12-08 18:23 | PRD v0.9 기술 스택 반영 (Claude API, gpt-transcribe, 로컬 MeloTTS, 태그 매칭) | Claude Code |
| v0.3 | 2026-12-08 17:51 | Gradio 스트리밍·발화 종료 감지 방식, STT 파일 제한 반영 | Claude Code |
| v0.2 | 2026-12-08 11:51 | 문서 ID MPj-01 정정, 일시 표기 통일, PRD v0.8 반영 | Claude Code |
| v0.1 | 2026-12-07 15:43 | PRD v1.1(현 v0.6) 기준 최초 작성 | Claude Code |
