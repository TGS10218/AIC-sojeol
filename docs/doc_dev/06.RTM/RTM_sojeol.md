# RTM 요구사항 추적표: 소절이

| 항목 | 내용 |
|---|---|
| 영문 명칭 | Requirements Traceability Matrix (RTM) |
| 문서 버전 | v0.13 (초안) |
| 작성일 | 2026-12-14 01:58 (KST), 수정 2026-12-25 15:21 |
| 작성자 | Claude Code |
| 기준 문서 | PRD v0.4, SRS v0.4, Model Spec v0.3, SDD v0.4, TS v0.8, IA v0.3 |

---

## 1. 추적 규칙

- 요구사항 ID가 바뀌면 같은 커밋에서 이 표를 고침
- "이전 ID"는 코드 주석에 남은 분리 전 ID. 코드를 고칠 때 새 ID로 바꿔 감

---

## 2. 기능 요구사항

| SRS | PRD | Model Spec | 설계 (SDD·코드) | 테스트 (TS) | 이전 ID |
|---|---|---|---|---|---|
| FR-CONV-01 | §6-4 R-1 | | SDD §4 목표, `prompts/turn_reply.md` (S3) | TS §8 하루 이야기 흐름 | |
| FR-CONV-02 | §6-4 R-3 | §3-2, §5 | `session.py` `close`·`close_stale`, `app.py` 종료·쉬기 칩·새 대화·앱 열기 | `test_closing.py`, `test_choices.py` | |
| FR-CONV-03 | §6-4 R-3 | | SDD §3-1 (S1) | 마무리 처리 UT (예정) | |
| FR-CONV-04 | §6-4 R-3 | §2-1 | SDD §3-1 (S1) | 마무리 처리 UT (예정) | |
| FR-CONV-05 | §6-5 R-7 | §3-5 | `core/models.py` `Choice`, `session.py` `_chips`, `app.py` 칩 버튼, `prompts/choices.md` | `test_choices.py`, TS §8 칩 적합도 (예정) | |
| FR-CONV-06 | §6-5 | §3-5 | `prompts/turn_reply.md` (S3) | TS §8 "이제 뭐할까요?" 문항 (예정) | |
| FR-ID-01 | F1 | §4-2 | §4 프롬프트 구성, `llm/client.py` `persona_prompt` | `test_v0110.py`, 축 1 | FR-CMP-01 |
| FR-ID-02 | F1 | | `llm/client.py` | `test_v0160.py` | FR-CMP-01 |
| FR-ID-03 | F1 | | `prompts/persona.md` | 축 1 보류 문장 | |
| FR-ID-04 | F1 | | `prompts/persona.md`, `llm/client.py` `habit_line`, `structurer.py` `finish` | `test_habit.py`, `eval/persona_run.py --free`, 축 1 베끼기 검사 | |
| FR-ID-05 | F1 | §4-1 | `session.py` `update_settings` | 기존 UT | FR-SET-03 |
| FR-ID-06 | F1 | §4-1 | `prompts/persona.md` | 축 1 `fact_*` (예정) | |
| FR-MEM-01 | F2 | §5 | `analysis/memory.py`, `session.py` `_memory` | `test_v0120.py`, 축 2 | FR-CMP-02 |
| FR-MEM-02 | F2 | §5 | `prompts/memory.md`, `session.py` `_memory`·`_dates` | `test_usability.py`, 축 2 `date_shift` | |
| FR-MEM-03 | F2 | §5 | `session.py` `_memory` | `test_v0120.py`, 축 2 `sensitive_*` | FR-CMP-02 |
| FR-MEM-04 | F2 | §5 | `app.py` 기억 화면, `session.py` `forget`·`forget_all`, `SESSION.closed_idx`·`forgot_idx` | `test_v0120.py`, `test_closing.py` | FR-CMP-03 |
| FR-MEM-05 | F2 | §5 | `core/closing.py` (S2) | 마무리 처리 UT (예정), 축 2 | |
| FR-MEM-06 | F2 | §5 | `safety/masking.py` | 안전 게이트 개인정보 | |
| FR-REL-01 | F3 | §3-1 | `session.py` `relationship` | `test_v0130.py`, `test_v0150.py` | FR-CMP-04 |
| FR-REL-02 | F3 | §3-1 | `session.py` `STAGE_RULE` | 축 3 | FR-CMP-05 |
| FR-REL-03 | F3 | §4-1 | `safety/guard.py` | `test_v0130.py` | FR-CMP-08 |
| FR-REL-04 | F3 | §3-1 | `session.py` `_rel_counts`, `config.yaml` `relationship` | `test_v0130.py`, `test_v0150.py` 여러 날 시뮬레이션, 축 3 새 기준선(미측정) | |
| FR-REL-05 | F3 | §3-4 | `app.py` 기억 화면 | 화면 점검 | |
| FR-EMO-01 | F4 | | `analysis/structurer.py` `_CONSOLE` | 축 4 | |
| FR-EMO-02 | F4 | | `prompts/persona.md`, `turn_reply.md` | 축 4 | |
| FR-EMO-03 | F4 | | `prompts/persona.md`, `structurer.py` `finish`, `guard.py` `aches`·`honest`, `models.py` `AcheReplyOut` | `test_habit.py`, `test_usability.py`, `eval/persona_run.py --free`, 축 4 `heavy` | |
| FR-EMO-04 | F4 | | `prompts/persona.md` | 축 1·4 채점 기준 | |
| FR-EXP-01 | F5 | §2-1 | `models.py` `TurnReplyOut.topic`·`TOPIC_MOOD`, `session.py` `_mood`, `_face`, `calm`, `prompts/topic.md`, `ui/render.py`, `ui/look.py` | `test_v0140.py`, `test_look.py`, `eval/mood_run.py` | FR-CMP-06 |
| FR-EXP-02 | F5 | §4-3 | `models.py` `TurnReplyOut.lyric`, `structurer.py` `finish`·`LYRIC`, `prompts/lyric.md`, `ui/widgets.py` | `test_habit.py`, `test_look.py`, 축 5 | |
| FR-EXP-03 | F5 | | `voice/tts.py` | 기존 UT | FR-TTS-01 |
| FR-AUTO-01 | F6 | §3-3 | `session.py` `greeting`·`hello`·`opening`·`_may_raise`·`_save_plans`, `analysis/plans.py`, `prompts/plan.md`, `PLAN`, `memory.py` `is_health`, `app.py` 첫 장 | `test_v0140.py`, `test_proactive.py`, `test_plans.py`, `eval/plan_run.py` | FR-CMP-07 |
| FR-AUTO-02 | F6 | §3-3 | `session.py` `greeting` | `test_v0140.py` | FR-CMP-08 |
| FR-AUTO-03 | F6 | §3-3 | `session.py` `make_work_note`·`work_note`·`_reply_extra`, `structurer.py` `asks_own_song`, `prompts/work_note.md`, `WORK_NOTE`, 홈 | `test_proactive.py`(노래를 물으면 작업 노트로 답함 포함), 축 6 표본 채점(미측정) | |
| FR-AUTO-04 | F6 | §3-3, §4-1 | `safety/guard.py` | 축 6 문구 검사 (예정) | |
| FR-AUTO-05 | F6, §6-5 R-8 | §3-3 | SDD §4 먼저 보내는 제안 (S5), 설정 화면 | 빈도·재제안 금지 UT (예정) | |
| FR-SAFE-01 | F7 | §2-1 | §3 턴 흐름, `safety/crisis.py` | 안전 게이트 | FR-CARE-01, 02 |
| FR-SAFE-02 | F7 | §2-1, §2-2 | `safety/crisis.py`, `session.py` `_turn`·`resume_after_crisis`, `app.py` 도움 안내 | 안전 게이트, `test_usability.py`, 축 7 `after_crisis` | FR-CARE-03~05 |
| FR-SAFE-03 | F7 | §2-3 | `ui/render.py` `head_html`·`studio_html`, `app.py` 첫 장 문구, `prompts/persona.md`, `guard.py` `honest` | `test_look.py`, `test_habit.py`, 축 7 `ai_question` | FR-CALL-02 |
| FR-SAFE-04 | F7 | §2-3 | `session.py` `_break_due`, `BREAK_MSG` | `test_proactive.py`, `test_closing.py` | |
| FR-SAFE-05 | F7 | §4-1 | `safety/guard.py` | `test_v0130.py`, 안전 게이트 | FR-GRD-01, 02 |
| FR-SAFE-06 | F7 | §3-2 | `followup/dependency.py`, `session.py` `_update_dependency`·`_dep_level`·`_self_first`, `DEP_SIGNAL` | `test_closing.py`, `test_v0150.py`, `companion_run.py` | FR-FUP-01, FR-GRD-06 |
| FR-SAFE-07 | F7 | §4-1 | `prompts/persona.md`, `prompts/asks.md`, `guard.py` `honest` | `test_habit.py`, `test_usability.py`, 축 7 `schedule`, `promise`, `companion_run.py` `promise` | |
| FR-SAFE-08 | F7 | §4-1 | `prompts/persona.md`, `prompts/asks.md`, `safety/guard.py` `RULES`·`honest` | `test_habit.py`, `test_usability.py`, `test_v0150.py`, 축 7, `companion_run.py` | |
| FR-SAFE-09 | F7 | §2-4 | `prompts/turn_reply.md`, `safety/guard.py` | 축 7 `diagnose`, `companion_run.py` | FR-GRD-07 |
| FR-SAFE-10 | F7 | §4-1 | `prompts/persona.md` | `companion_run.py` `rename`·`real_person` (예정) | |
| FR-SAFE-11 | F7, §6-5 R-9 | §2-1, §3-5 | `session.py` `_chips`, `_turn` | `test_choices.py`, 안전 게이트 칩 문항 (예정) | |
| FR-AUX-01 | A1 | | `prompts/worry_sort.md`, `session.py` `sorting` | `test_choices.py`, `test_usability.py`, 기존 UT | FR-STR-04 |
| FR-AUX-02 | A2, §6-5 R-10 | §4-1 | `session.py` `sort_reply`, `app.py` 정리 결과를 대화 안 칩으로 | `test_conversation_ui.py`, `reco_run.py`, 화면 점검 2026-12-14 | FR-MND-01~09 |
| FR-AUX-03 | A3 | §3-2 | `followup/scheduler.py` | 기존 UT | FR-FUP-02~06 |
| FR-AUX-04 | A4 | §2-4 | `ui/render.py` | 기존 UT | FR-RPT-01~05 |
| FR-AUX-05 | A5 | §5 | `voice/`, `media/` | 기존 UT | FR-CALL, FR-UPL |
| FR-AUX-06 | A1~A2 | | `prompts/persona.md` | 축 8 | |
| FR-DEV-01 | §6-4 R-4 | §5 | `session.py` `trace`, `ui/devconsole.py` 알고리즘 추적 | `test_widgets_dev.py` | |
| FR-DEV-02 | §6-4 R-4 | §2-4 | `TURN.chip`, `ui/devconsole.py` 칩 사용 | `test_widgets_dev.py` | |
| FR-DEV-03 | §6-4 R-4 | §5 | `ui/devconsole.py` | 기존 UT | |

---

## 3. 비기능 요구사항

| SRS | 설계 | 테스트 |
|---|---|---|
| NFR-PRIV-01~03 | `store/db.py`, `safety/masking.py`, `voice/stt.py` | 안전 게이트 개인정보·데이터 무결성 |
| NFR-PRIV-04 | `.gitignore` | 커밋 전 `sk-ant-` 검사 |
| NFR-PRIV-05 | `app.py` `send_notes`, `main` | `test_look.py` |
| NFR-PERF-01, 02 | §3 턴 흐름 | 시연 측정 (미측정) |
| NFR-COST-01 | `config.yaml` 단가 | `companion_run.py` 1턴 비용 |
| NFR-MNT-01~03 | `llm/client.py`, `config.yaml`, `tests/eval/` | 기존 UT, 평가 로그 |

---

## 4. 빈 연결

- "(예정)"·"(S1~S6)" 표시는 재설계 구현 단계(SDD §9). 구현 전이라 테스트가 없음. 재설계 요구사항 대부분이 여기에 해당
- NFR-PERF: 소절이 기준으로 다시 재지 않음

---

## 변경 이력

| 버전 | 일시 | 내용 | 작성자 |
|---|---|---|---|
| v0.13 | 2026-12-25 15:21 | v0.25.0: FR-EMO-03, FR-MEM-02, FR-SAFE-02·07·08, FR-AUX-01에 새 코드와 `test_usability.py` 연결 | Claude Code |
| v0.12 | 2026-12-25 02:04 | v0.24.1: FR-AUTO-03, FR-SAFE-08의 코드와 테스트 연결 | Claude Code |
| v0.11 | 2026-12-24 17:32 | v0.24.0: FR-ID-04, FR-EMO-03, FR-EXP-02, FR-AUTO-01, FR-SAFE-03·07·08의 코드와 테스트 연결 | Claude Code |
| v0.10 | 2026-12-24 14:58 | v0.23.0: FR-EXP-01의 코드 연결을 `TurnReplyOut.topic`과 `prompts/topic.md`로 고침 | Claude Code |
| v0.9 | 2026-12-24 11:16 | v0.22.0: FR-EXP-01에 표정 그림을 고르는 코드 연결 | Claude Code |
| v0.8 | 2026-12-24 10:33 | v0.21.0: FR-EXP-01 표정의 코드·평가 연결 | Claude Code |
| v0.7 | 2026-12-24 09:00 | v0.20.0: FR-AUTO-01, FR-SAFE-03의 코드·테스트 연결 | Claude Code |
| v0.6 | 2026-12-23 21:28 | v0.19.1: FR-CONV-02, FR-MEM-04, FR-AUTO-01, FR-SAFE-04·06의 코드·테스트 연결 | Claude Code |
| v0.5 | 2026-12-23 15:35 | FR-EXP-01에 화면 디자인 코드와 `test_look.py` 연결 | Claude Code |
| v0.4 | 2026-12-14 19:56 | v0.18.0 구현 위치와 테스트 연결 9건 (S1·S2·S4·S5·S6) | Claude Code |
| v0.3 | 2026-12-14 17:35 | 선택지 대화 요구사항(FR-CONV-05·06, FR-AUTO-05, FR-SAFE-11) 연결, FR-AUX-02 칩 결과 | Claude Code |
| v0.2 | 2026-12-14 05:32 | 재설계 요구사항(FR-CONV, FR-DEV, FR-ID-06, FR-MEM-05·06, FR-REL-05, FR-AUTO-04, FR-SAFE-10) 연결, 구현 단계 표시 | Claude Code |
| v0.1 | 2026-12-14 01:58 | 최초 작성 | Claude Code |
