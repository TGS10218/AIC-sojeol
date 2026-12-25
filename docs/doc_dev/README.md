# 소절이 문서 체계

애자일 V모델 기반 문서 목록과 운영 방식

| 항목 | 내용 |
|---|---|
| 문서 버전 | v0.15 |
| 작성일 | 2026-12-14 01:57 (KST), 수정 2026-12-25 15:22 |
| 기준 코드 | v0.25.0 |

---

## 1. 문서 목록

| 단계 | 문서 | 영문 명칭 | 파일 | 검증 짝 |
|---|---|---|---|---|
| 요구사항 | PRD 제품 요구사항 정의서: 컴패니언 정의, 정체성, 주·보조 기능, 경험 가설 | Product Requirements Document | [PRD](01.PRD/PRD_sojeol.md) | TS §6 인수 기준 |
| 요구사항 | SRS 소프트웨어 요구사항 명세서: FR·NFR ID | Software Requirements Specification | [SRS](02.SRS/SRS_sojeol.md) | TS §2~§5 |
| 요구사항 | Model Spec 모델 행동 명세: 안전·관계·표현·기억 규칙과 근거 링크 | Model Spec | [Model Spec](03.SPEC/MODEL_SPEC_sojeol.md) | TS §5 축 7, 안전 게이트 |
| 설계 | SDD 설계서: 아키텍처, 턴 흐름, 프롬프트 구성, 상태 규칙, 데이터 | Software Design Description | [SDD](04.SDD/SDD_sojeol.md) | TS §2 단위, §3 통합 |
| 테스트 | TS 테스트·평가 명세서: 단위·게이트·8개 평가 축·인수 기준 | Test Specification | [TS](05.TS/TS_sojeol.md) | |
| 테스트 | USABILITY 사용성 평가와 기능 검토: 과제 9개, 문제 43개와 고친 것, 한계 | Usability Evaluation Report | [USABILITY](05.TS/USABILITY_sojeol.md) | `tests/test_usability.py` |
| 추적 | RTM 요구사항 추적표: SRS ↔ PRD·Model Spec·SDD·TS | Requirements Traceability Matrix | [RTM](06.RTM/RTM_sojeol.md) | 전 단계 |
| 설계 | IA 정보 구조·화면 흐름: 지금 화면, 대화 중심 목표 구조, 대화가 끝나는 경로 | Information Architecture | [IA](07.IA/IA_sojeol.md) | SDD §9 S4 화면 점검 |
| 설계 | DESIGN 화면 디자인 기준: 캐릭터 그림 쓰는 법, 색, 글꼴, 상태별로 빼는 것 | Visual Design Guide | [DESIGN](08.DESIGN/DESIGN_sojeol.md) | `tests/test_look.py` |

```mermaid
flowchart LR
  PRD --> SRS & SPEC[Model Spec] --> SDD --> CODE[구현]
  CODE --> UT[TS 단위] --> GATE[안전 게이트] --> EV[TS 평가 축] --> ACC[TS 인수 기준]
  SDD -.검증.- UT
  SPEC -.검증.- GATE
  SRS -.검증.- EV
  PRD -.검증.- ACC
```

- 읽는 순서: 처음 보는 사람은 PRD §0·§2 → TS §5. 개발은 SRS → SDD → RTM
- 재설계 (2026-12-14): 고민 해결 흐름이 기본이던 엔진을 대화 중심으로 바꾸는 중. 원칙은 PRD §6-4, 구현 순서는 SDD §9, 평가 계획은 TS §8
- 설계 동기가 된 실제 사례: [companion_cases](../ref/companion_cases/README.md) (나무위키 출발 요약, 근거 인용 아님)

---

## 2. 만들지 않은 문서

| 문서 | 영문 명칭 | 처리 |
|---|---|---|
| SB 화면설계서 | Storyboard | IA §3 화면 표로 대신함. 화면이 여섯 개 남짓이고 Gradio 구성이라 화면별 상세 설계서는 과함. IA는 2026-12-14 재설계로 만듦 |
| SA 시스템 아키텍처 | System Architecture | SDD §2~§3에 합침 (모듈 수가 적고 서버·앱 분리 없음) |
| UAT 인수 테스트 | User Acceptance Test | TS §6 인수 기준에 합침 (외부 인수 주체 없음, 경험 가설 설문만 별도) |
| ERD, API 명세 | Entity Relationship Diagram, Application Programming Interface Specification | SDD §6 데이터, 함수 시그니처의 정본은 코드 |
| 결함 관리 대장 | Defect Log | 평가 로그와 TS §7 측정 기록으로 대신함 |

---

## 3. 운영 규칙

- **반영 순서**: PRD → SRS·Model Spec → SDD → TS → RTM. ID가 바뀌면 같은 커밋에서 RTM까지
- **버전**: 초안·검토 중 v0.x, 사용자 승인 기준선 v1.0. 각 문서 끝 변경 이력 표 (최신이 맨 위)
- **일시**: `YYYY-MM-DD HH:MM` (KST), 추정하지 않고 시계로 확인
- **근거**: 외부 자료는 `docs/ref/sources/`에 요약 파일(원문 주소, 읽은 시각, 원문·요약본 여부)을 두고 링크. 근거가 없으면 "설계 선택"

### 3-1. 애자일 V모델 운영

**문서는 큰 V로 기준선을 두고, 구현·검증은 짧은 반복으로**

| 구분 | 대상 | 방식 |
|---|---|---|
| 큰 V (기준선) | PRD, SRS, Model Spec, SDD, RTM | 바뀌면 반영 순서대로 고침 |
| 작은 반복 | 프롬프트·코드, TS 평가 | 채택 기준 정하기 → 고치기 → pytest·안전 게이트 → 바꾼 축 평가 3회 → 판단 → 기록 |

- 반복 규칙
  - 시작할 때 바꿀 것, 볼 축, 채택·되돌림 기준을 적음 (TS §4)
  - 기준에 못 미치면 되돌리고 결과만 기록
  - 안전 관련 테스트(안전 게이트, 축 7)는 모든 반복에서 다시 실행
- 쓰지 않는 것: 긴 스프린트, 요구사항 관리 도구, RTM 자동 생성 (프로젝트 규모에 비해 큼)

---

## 4. 출처

- 이 프로젝트는 헬스케어 교육과정 미니 프로젝트 "뭔일"을 개발하다 다른 갈래로 발전시켜 2026-12-13에 시작했다. 분리 시점 코드는 git 태그 `v0.16.0`

---

## 변경 이력

| 버전 | 일시 | 내용 | 작성자 |
|---|---|---|---|
| v0.15 | 2026-12-25 15:22 | USABILITY 신설. v0.25.0 사용성 평가에서 고친 것을 PRD, SRS, Model Spec, SDD, TS, RTM, IA, DESIGN에 반영 | Claude Code |
| v0.14 | 2026-12-25 02:04 | v0.24.1 말버릇 기준 다시 재기, 안전 답 보강을 SRS, SDD, TS, RTM에 반영 | Claude Code |
| v0.13 | 2026-12-24 17:55 | v0.24.0 말버릇, 가사 칸, 일정 다음 날 묻기, 안전 답 보강을 PRD, SRS, Model Spec, IA, SDD, TS, RTM, DESIGN에 반영 | Claude Code |
| v0.12 | 2026-12-24 14:58 | v0.23.0 온화한 미소와 표정 고르기 기준 90%를 DESIGN, TS, SDD, RTM에 반영 | Claude Code |
| v0.11 | 2026-12-24 11:48 | v0.22.3 볼까지 함께 웃는 표정을 DESIGN, TS에 반영 | Claude Code |
| v0.10 | 2026-12-24 11:39 | v0.22.2 팔자주름 없앤 표정을 DESIGN, TS에 반영 | Claude Code |
| v0.9 | 2026-12-24 11:27 | v0.22.1 웃는 눈꼬리와 입술 두께를 DESIGN, TS에 반영 | Claude Code |
| v0.8 | 2026-12-24 11:16 | v0.22.0 표정 8가지 변형을 DESIGN, SRS, SDD, TS, RTM에 반영 | Claude Code |
| v0.7 | 2026-12-24 10:53 | v0.21.1 표정 다듬기를 DESIGN에 반영 | Claude Code |
| v0.6 | 2026-12-24 10:33 | v0.21.0 표정을 DESIGN, IA, SRS, Model Spec, SDD, TS, RTM에 반영 | Claude Code |
| v0.5 | 2026-12-24 09:00 | v0.20.0 화면 개편을 DESIGN, IA, SRS, Model Spec, TS, RTM에 반영 | Claude Code |
| v0.4 | 2026-12-23 21:28 | v0.19.1 결함 수정을 SRS, Model Spec, SDD, TS, RTM, IA에 반영 | Claude Code |
| v0.3 | 2026-12-23 15:35 | DESIGN 신설 (확정 캐릭터 그림에 맞춘 화면 디자인) | Claude Code |
| v0.2 | 2026-12-14 05:33 | IA 신설(대화 중심 재설계), 재설계 문서 위치와 사례 노트 안내, SB는 IA로 대신 | Claude Code |
| v0.1 | 2026-12-14 01:57 | 소절이 문서 체계로 새로 작성. IA·SB·SA·UAT는 생략하거나 합침 | Claude Code |
