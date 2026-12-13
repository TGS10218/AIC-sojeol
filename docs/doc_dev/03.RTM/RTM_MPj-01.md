# 뭔일 (Mwonil) RTM

요구사항 추적 매트릭스

| 항목 | 내용 |
|---|---|
| 문서 ID | RTM_MPj-01 |
| 문서 버전 | v0.16 |
| 기준 문서 | PRD v0.17, SRS v0.9, POL v0.9, IA v0.5, SB v0.7, SDD v0.14, TS v0.15, UAT v0.8 |
| 최초 작성일 | 2026-12-07 15:46 |
| 문서 수정일 | 2026-12-13 11:57 |
| 상태 | 초안 |

---

## 1. 개요

- **추적 방향**: PRD → SRS → 화면(IA·SB) → 모듈(SDD) → 테스트(TS) → 인수(UAT)
- **갱신 시점**: 요구사항·화면·모듈·테스트 ID가 바뀔 때마다 같은 커밋에서 갱신
- **누락 표시**: 매핑이 없으면 `미정의`, §4에 모아 관리
- **삭제 ID**: SRS에서 삭제한 ID는 "삭제"로 남겨 이력 추적

---

## 2. 기능 요구사항 추적

| PRD | SRS | 화면 | 모듈 | 테스트 | 인수 |
|---|---|---|---|---|---|
| F1 | FR-CALL-01 | H01, C01 | core.session | TC-03 | UAT-01 |
| F1 | FR-CALL-02 | C01 | ui.chat | TC-03 | UAT-01 |
| F1 | FR-CALL-03 | C01 | voice.vad | UT-VOICE-01, TC-29, TC-36 | UAT-01 |
| F1 | FR-CALL-04 | C01 | voice.stt | IT-02, TC-05 | UAT-01 |
| F1 | FR-CALL-05 | C01 | core.session, llm | TC-05 | UAT-01 |
| F1 | FR-CALL-06 | C01 | ui.chat | TC-03 | UAT-01 |
| F1 | FR-CALL-07 | | voice.stt, store.media_files | UT-VOICE-02, IT-02, IT-16, TC-24, TC-40 | 안전 인수 |
| F1 | FR-CALL-08 | C01, R02 | core.session | TC-10, TC-32 | UAT-01 |
| F1 | FR-CALL-09 | C01 | voice.stt, core.session | TC-06 | |
| F1 | FR-TXT-01 | C01 | core.session | IT-01, IT-12 | UAT-02 |
| F1 | FR-TXT-02 | C01 | core.session | IT-01 | UAT-02 |
| F1 | FR-TXT-03 | 삭제 | – | – | – |
| F1 | FR-UPL-01 | C01 | ui.chat, media.frames | TC-30, TC-34 | UAT-02 |
| F1 | FR-UPL-02 | C01, P04 | core.session | UT-CORE-01, IT-12, TC-30 | 안전 인수 |
| F1 | FR-UPL-03 | C01 | media.frames, analysis.structurer | UT-MEDIA-01, IT-14, TC-30, EV-13 | UAT-02, UAT-06 |
| F1 | FR-UPL-04 | C01 | media.frames | UT-MEDIA-02, TC-31 | |
| F1 | FR-UPL-05 | | media.frames, store.media_files | UT-MEDIA-01~02, UT-CORE-02, IT-12, IT-16, TC-24 | 안전 인수 |
| F1 | FR-UPL-06 | C01, P04 | ui.chat, core.session | UT-CORE-02, TC-41 | |
| F2 | FR-STR-01 | R02 | analysis.structurer | IT-01, IT-13, EV-02 | UAT-G2 |
| F2 | FR-STR-02 | R02 | llm.client | UT-LLM-02, IT-09 | |
| F2 | FR-STR-03 | R02, R01 | ui.mindset, ui.status | TC-10, TC-37 | UAT-01 |
| F2 | FR-STR-04 | C01 | analysis.structurer, core.session | IT-13, TC-32, EV-12 | UAT-01, UAT-G1 |
| F2 | FR-STR-05 | H01 | analysis.structurer | UT-CORE-03, TC-27 | UAT-01 |
| F3 | FR-MND-01 | R02 | analysis.mindset | UT-MND-06, TC-11 | UAT-G3 |
| F3 | FR-MND-02 | R02 | analysis.mindset | IT-01, EV-03 | UAT-G3 |
| F3 | FR-MND-03 | R02 | analysis.mindset | UT-MND-01~03 | UAT-G3 |
| F3 | FR-MND-04 | S01, R02 | analysis.mindset | UT-MND-04 | |
| F3 | FR-MND-05 | R02 | analysis.mindset | UT-MND-05, UT-MND-07, TC-11 | UAT-G3 |
| F3 | FR-MND-06 | R02 | analysis.mindset | UT-MND-06, EV-04 | UAT-G4 |
| F3 | FR-MND-07 | R02 | analysis.mindset, ui.mindset | TC-11 | UAT-01 |
| F3·F6 | FR-MND-08 | | analysis.mindset | IT-08 | |
| F3 | FR-MND-09 | R02 | analysis.mindset | UT-MND-05, EV-10, EV-11 | UAT-G9 |
| F4 | FR-RPT-01 | R01 | analysis.structurer, ui.status | TC-37, EV-07 | UAT-G5 |
| F4 | FR-RPT-02 | T01 | ui.trend | TC-15 | UAT-G5 |
| F4 | FR-RPT-03 | T01 | ui.trend | TC-15 | UAT-G5 |
| F4 | FR-RPT-04 | T01 | ui.trend | TC-15 | UAT-G5 |
| F4·F6 | FR-RPT-05 | T01 | ui.trend | TC-16 | UAT-05 |
| F5 | FR-CARE-01 | C01 | safety.crisis | IT-03, IT-14, TC-08 | UAT-04 |
| F5 | FR-CARE-02 | | safety.crisis | UT-SAFE-02~05, EV-06 | UAT-G6 |
| F5 | FR-CARE-03 | | core.session | IT-03 | UAT-04 |
| F5 | FR-CARE-04 | E01 | voice.tts | TC-08 | UAT-04 |
| F5 | FR-CARE-05 | E01 | ui.help | TC-09 | UAT-04 |
| F5 | FR-CARE-06 | | safety.crisis, core.session | IT-04 | |
| F5 | FR-CARE-07 | | safety.care_level | UT-SAFE-06~09, UT-SAFE-12, IT-05, EV-05 | UAT-G6 |
| F5 | FR-CARE-08 | R02 | ui.mindset | TC-12 | UAT-03 |
| F5 | FR-CARE-09 | H01, E01 | core.session | IT-11, TC-20 | |
| F6 | FR-FUP-01 | | followup.dependency | UT-FUP-01~02 | UAT-G7 |
| F6 | FR-FUP-02 | | followup.scheduler | UT-FUP-03~04, IT-06 | UAT-G7 |
| F6 | FR-FUP-03 | F01 | followup.scheduler | UT-FUP-04, TC-17 | UAT-05 |
| F6 | FR-FUP-04 | H01 | followup.scheduler | UT-FUP-05, TC-16 | UAT-05 |
| F6 | FR-FUP-05 | F01 | followup.scheduler | TC-16 | UAT-05 |
| F6 | FR-FUP-06 | S01 | followup.scheduler | UT-FUP-06, IT-07, TC-18 | UAT-05 |
| F7 | FR-TTS-01 | C01 | voice.tts | UT-VOICE-03, TC-25 | |
| F7 | FR-TTS-02 | C01 | voice.tts | TC-25 | |
| F9 | FR-EXP-01 | T01 | ui.trend | TC-26 | |
| F10 | FR-RT-01 | 삭제 | – | – | – |
| §8 | FR-RES-01 | R01, R02 | ui.status, ui.mindset | TC-37 | UAT-01 |
| §8 | FR-RES-02 | R01, R02 | ui.status, ui.mindset | TC-38, TC-39 | UAT-01 |
| §8 | FR-RES-03 | R01, R02, H01 | core.session | UT-CORE-04, TC-38 | UAT-01 |
| §8 | FR-RES-04 | R01, R02, C01 | core.session | UT-CORE-04, IT-15, TC-39 | UAT-07 |
| §8 | FR-HIS-01 | H01, T01, S01 | ui.sidebar, core.session | UT-CORE-03, TC-27 | UAT-01 |
| §8 | FR-HIS-02 | H01, R02, C01 | core.session | IT-15, TC-27 | |
| §8 | FR-SET-01 | S01 | store.db | TC-18 | UAT-05 |
| §8 | FR-SET-02 | S01 | store.db | TC-19, UT-MND-04 | |
| §1·§8 | FR-SET-03 | S01, C01 | store.db, llm.prompts | TC-33 | |
| §8·§9-2 | FR-SET-04 | S01, P05 | store.db, store.media_files | UT-MEDIA-04, TC-40 | 안전 인수 |
| §9-7·§10 | FR-GRD-01 | 전체 | safety.guard | UT-SAFE-10, EV-08 | 안전 인수 |
| §9-7·§10 | FR-GRD-02 | 전체 | safety.guard | UT-SAFE-11 | |
| §8·§10 | FR-GRD-03 | C01, R01, R02, F01 | ui | TC-14 | 안전 인수 |
| §10 | FR-GRD-04 | R01, T01 | ui | TC-15 | |
| §10 | FR-GRD-05 | R02 | analysis.structurer, ui.mindset | TC-13 | |
| §10 | FR-GRD-06 | C01 | core.session, followup.dependency | TC-28, UT-CMP-09, EV-20 | |
| §9-7·§10 | FR-GRD-07 | R02, C01 | safety.guard, llm.prompts | TC-35 | 안전 인수 |
| F11 | FR-CMP-01 | C01, R02 | llm.client, llm.prompts | UT-CMP-01, UT-CMP-10, EV-16, EV-19, EV-21 | |
| F11 | FR-CMP-02 | C01 | analysis.memory, core.session, llm.prompts | UT-CMP-02, EV-17 | |
| F11 | FR-CMP-03 | S01 | core.session, store.db, app | UT-CMP-03 | |
| F11 | FR-CMP-04 | S01 | core.session, store.db | UT-CMP-04·08 | |
| F11 | FR-CMP-05 | C01, R02 | core.session | UT-CMP-05, EV-18 | |
| F11 | FR-CMP-06 | C01 | core.session, ui.render | UT-CMP-06 | |
| F11 | FR-CMP-07 | H01 | core.session, ui.render | UT-CMP-07·08 | |
| F11 | FR-CMP-08 | C01, H01 | core.session, safety.guard | UT-CMP-05·06·07·09, EV-18·19·20 | |

---

## 3. 비기능 요구사항 추적

| PRD | SRS | 설계 | 테스트 | 인수 |
|---|---|---|---|---|
| §13 | NFR-PERF-01 | SA §4-1 병렬 처리 | TC-05, EV-11 | UAT-G1 |
| | NFR-PERF-02 | SA §4-2 | TC-10 | |
| §6 F5 | NFR-PERF-03 | SDD §3-3 | TC-08 | UAT-04 |
| §13 | NFR-AIQ-01 | voice.stt | EV-01 | UAT-G1 |
| §13 | NFR-AIQ-02 | analysis.structurer | EV-02 | UAT-G2 |
| §13 | NFR-AIQ-03 | analysis.mindset | EV-03 | UAT-G3 |
| §13 | NFR-AIQ-04 | analysis.mindset | EV-04 | UAT-G4 |
| §13 | NFR-AIQ-05 | safety.care_level | EV-05 | UAT-G6 |
| §13 | NFR-AIQ-06 | safety.crisis | EV-06 | UAT-G6 |
| §13 | NFR-AIQ-07 | analysis.structurer | EV-07 | UAT-G5 |
| §13 | NFR-USE-01 | 삭제 | – | – |
| §13 | NFR-USE-02 | analysis.mindset | | UAT-Q2 |
| §8 | NFR-USE-03 | 삭제 | – | – |
| §8 | NFR-USE-04 | 삭제 | – | – |
| §8 | NFR-USE-05 | SDD §5-1 | EV-09, EV-14, EV-15 | UAT-Q3, UAT-Q6 |
| §13 | NFR-USE-06 | analysis.mindset | EV-10 | UAT-Q4 |
| §11 | NFR-PRIV-01 | SA §6, store.media_files | TC-24, IT-16 | 안전 인수 |
| §11 | NFR-PRIV-02 | safety.masking | UT-SAFE-01, IT-10 | |
| §11 | NFR-PRIV-03 | POL §5, voice.stt, media.frames | UT-VOICE-02, IT-02, UT-CORE-01, IT-12, IT-16 | 안전 인수 |
| §11 | NFR-PRIV-04 | SA §6 | TC-24 | |
| §12 | NFR-ENV-01 | SA §6 | 설치 확인 | |
| §12 | NFR-ENV-02~03 | SA §6 | TC-23 | |
| §4-2 | NFR-ENV-04~05 | SA §1 | 설계 제약 | |
| §9-4 | NFR-MNT-01 | llm.client | UT-LLM-01 | |
| | NFR-MNT-02 | SDD §7 | 코드 리뷰 | |
| §14 | NFR-MNT-03 | eval/ | EV-01~15 | |

### 3-1. 정책·화면 상태 추적

| 기준 | 테스트 |
|---|---|
| POL §6 마이크 거부 | TC-04 |
| POL §6 카메라 거부 | TC-41 |
| POL §7 예외 처리 | UT-SAFE-05, IT-09, TC-06, TC-21, TC-22 |
| SB 빈 상태 | TC-02 |
| SDD §6 삭제 규칙 | UT-STORE-01 |

---

## 4. 누락·미정의 항목

| 항목 | 사유 | 처리 |
|---|---|---|
| NFR-PERF-02, FR-UPL-04, FR-UPL-06, FR-SET-03 인수 | UAT 직접 항목 없음 | TS 결과로 갈음 |
| FR-TXT-03, FR-RT-01, NFR-USE-01·03·04 | PRD v0.11에서 삭제 | 매핑 없음, 행만 유지 |
| FR-CMP-01~08 인수 | F11(컴패니언 층) 확장 트랙 기준선만 확정 | 반복 M1~M5에서 IA·SB·SDD·TS를 정한 뒤 채움 |

---

## 변경 이력

| 버전 | 일시 | 내용 | 작성자 |
|---|---|---|---|
| v0.16 | 2026-12-13 11:57 | 컴패니언 M6: FR-CMP-01에 UT-CMP-10, EV-21 매핑 | Claude Code |
| v0.15 | 2026-12-13 11:46 | 컴패니언 M5: UT-CMP-08·09, EV-19·20 매핑 추가 (FR-GRD-06, FR-CMP-01·04·07·08) | Claude Code |
| v0.14 | 2026-12-13 11:35 | 컴패니언 M4: FR-CMP-06(C01, UT-CMP-06), FR-CMP-07(H01, UT-CMP-07), FR-CMP-08 전체 매핑 | Claude Code |
| v0.13 | 2026-12-12 22:55 | 컴패니언 M3: FR-CMP-04(S01, UT-CMP-04), FR-CMP-05(C01·R02, UT-CMP-05·EV-18), FR-CMP-08 일부 매핑 | Claude Code |
| v0.12 | 2026-12-12 22:39 | 컴패니언 M2: FR-CMP-02를 C01·analysis.memory·UT-CMP-02·EV-17, FR-CMP-03을 S01·UT-CMP-03에 매핑 | Claude Code |
| v0.11 | 2026-12-12 18:42 | 컴패니언 M1: FR-CMP-01을 C01·R02, llm.client·prompts, UT-CMP-01·EV-16에 매핑 | Claude Code |
| v0.10 | 2026-12-12 18:30 | SRS v0.9 기준: FR-CMP-01~08 행 추가 (화면·모듈·테스트 미정, §4에 기록) | Claude Code |
| v0.9 | 2026-12-09 18:24 | 기준 문서 버전 갱신 (PRD v0.15, SRS v0.8, IA v0.5, SB v0.7, TS v0.9, UAT v0.8), 매핑 변경 없음 | Claude Code |
| v0.8 | 2026-12-09 16:56 | SRS v0.7 기준 재매핑: FR-UPL-06, FR-STR-05, FR-RES-01~04, FR-SET-04 추가, 구조화 화면을 R02로, 사이드바(FR-HIS) 모듈, 새 UT·IT·TC·EV·UAT 연결 | Claude Code |
| v0.7 | 2026-12-09 14:10 | F8 삭제 반영: FR-TXT-01~03을 F1에 매핑, FR-GRD-07·TC-35 매핑 | Claude Code |
| v0.6 | 2026-12-09 13:20 | SRS v0.5 기준 재매핑: FR-UPL-01~05, FR-STR-04, FR-SET-03 추가, 삭제 ID 5개 표시, C02 제거, 새 UT·IT·TC·EV·UAT 연결 | Claude Code |
| v0.5 | 2026-12-09 09:55 | FR-MND-09, NFR-USE-06, EV-10·11, UAT-G9·Q4 매핑, NFR-PRIV-03 테스트 연결 | Claude Code |
| v0.4 | 2026-12-08 18:23 | UT-VOICE-03 매핑, FR-GRD-03 화면 범위 변경 | Claude Code |
| v0.3 | 2026-12-08 17:51 | TC-29, UT-STORE-01 매핑 | Claude Code |
| v0.2 | 2026-12-08 11:51 | 문서 ID MPj-01 정정, 일시 표기 통일, PRD v0.8 반영 | Claude Code |
| v0.1 | 2026-12-07 15:46 | PRD v1.1(현 v0.6) 기준 최초 작성 | Claude Code |
