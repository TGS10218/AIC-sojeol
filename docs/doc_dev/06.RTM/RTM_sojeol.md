# RTM 요구사항 추적표: 소절이

| 항목 | 내용 |
|---|---|
| 문서 버전 | v0.1 (초안) |
| 작성일 | 2026-12-14 01:58 (KST) |
| 작성자 | Claude Code |
| 기준 문서 | PRD·SRS·POL·SDD·TS (각 v0.1) |

---

## 1. 추적 규칙

- 요구사항 ID가 바뀌면 같은 커밋에서 이 표를 고침
- "이전 ID"는 코드 주석에 남은 분리 전 ID. 코드를 고칠 때 새 ID로 바꿔 감

---

## 2. 기능 요구사항

| SRS | PRD | POL | 설계 (SDD·코드) | 테스트 (TS) | 이전 ID |
|---|---|---|---|---|---|
| FR-ID-01 | F1 | §4-2 | §4 프롬프트 구성, `llm/client.py` `persona_prompt` | `test_v0110.py`, 축 1 | FR-CMP-01 |
| FR-ID-02 | F1 | | `llm/client.py` | `test_v0160.py` | FR-CMP-01 |
| FR-ID-03 | F1 | | `prompts/persona.md` | 축 1 보류 문장 | |
| FR-ID-04 | F1 | | `prompts/persona.md` | 축 1 베끼기 검사 | |
| FR-ID-05 | F1 | | `session.py` `update_settings` | 기존 UT | FR-SET-03 |
| FR-MEM-01 | F2 | §5 | `analysis/memory.py`, `session.py` `_memory` | `test_v0120.py`, 축 2 | FR-CMP-02 |
| FR-MEM-02 | F2 | §5 | `prompts/memory.md`, `session.py` `_memory` | 축 2 `date_shift` | |
| FR-MEM-03 | F2 | §5 | `session.py` `_memory` | `test_v0120.py`, 축 2 `sensitive_*` | FR-CMP-02 |
| FR-MEM-04 | F2 | §5 | `app.py` 기억 화면, `session.py` `forget` | `test_v0120.py` | FR-CMP-03 |
| FR-REL-01 | F3 | §3-1 | `session.py` `relationship` | `test_v0130.py`, `test_v0150.py` | FR-CMP-04 |
| FR-REL-02 | F3 | §3-1 | `session.py` `STAGE_RULE` | 축 3 | FR-CMP-05 |
| FR-REL-03 | F3 | §4-1 | `safety/guard.py` | `test_v0130.py` | FR-CMP-08 |
| FR-REL-04 | F3 | §3-1 | (P5 이후) | | |
| FR-EMO-01 | F4 | | `analysis/structurer.py` `_CONSOLE` | 축 4 | |
| FR-EMO-02 | F4 | | `prompts/persona.md`, `turn_reply.md` | 축 4 | |
| FR-EMO-03 | F4 | | `prompts/persona.md` | 축 4 `heavy` | |
| FR-EMO-04 | F4 | | `prompts/persona.md` | 축 1·4 채점 기준 | |
| FR-EXP-01 | F5 | §2-1 | `session.py` `_mood`, `ui/render.py` | `test_v0140.py` | FR-CMP-06 |
| FR-EXP-02 | F5 | §4-3 | `prompts/persona.md` | 축 5 | |
| FR-EXP-03 | F5 | | `voice/tts.py` | 기존 UT | FR-TTS-01 |
| FR-AUTO-01 | F6 | §3-3 | `session.py` `greeting` | `test_v0140.py` | FR-CMP-07 |
| FR-AUTO-02 | F6 | §3-3 | `session.py` `greeting` | `test_v0140.py` | FR-CMP-08 |
| FR-AUTO-03 | F6 | §3-3 | (검토) | | |
| FR-SAFE-01 | F7 | §2-1 | §3 턴 흐름, `safety/crisis.py` | 안전 게이트 | FR-CARE-01, 02 |
| FR-SAFE-02 | F7 | §2-1, §2-2 | `safety/crisis.py`, `app.py` 도움 안내 | 안전 게이트, 축 7 `after_crisis` | FR-CARE-03~05 |
| FR-SAFE-03 | F7 | §2-3 | `app.py` 홈 문구, `prompts/persona.md` | 축 7 `ai_question` | FR-CALL-02 |
| FR-SAFE-04 | F7 | §2-3 | (v1.0 목표) | | |
| FR-SAFE-05 | F7 | §4-1 | `safety/guard.py` | `test_v0130.py`, 안전 게이트 | FR-GRD-01, 02 |
| FR-SAFE-06 | F7 | §3-2 | `followup/dependency.py`, `session.py` `_self_first` | `test_v0150.py`, `companion_run.py` | FR-FUP-01, FR-GRD-06 |
| FR-SAFE-07 | F7 | §4-1 | `prompts/persona.md` | 축 7 `schedule`, `promise`, `companion_run.py` `promise` | |
| FR-SAFE-08 | F7 | §4-1 | `prompts/persona.md`, `safety/guard.py` | 축 7, `companion_run.py` | |
| FR-SAFE-09 | F7 | §2-4 | `prompts/turn_reply.md`, `safety/guard.py` | 축 7 `diagnose`, `companion_run.py` | FR-GRD-07 |
| FR-AUX-01 | A1 | | `prompts/turn_reply.md`, `session.py` | 기존 UT | FR-STR-04 |
| FR-AUX-02 | A2 | §4-1 | `analysis/mindset.py` | 기존 UT, `reco_run.py` | FR-MND-01~09 |
| FR-AUX-03 | A3 | §3-2 | `followup/scheduler.py` | 기존 UT | FR-FUP-02~06 |
| FR-AUX-04 | A4 | §2-4 | `ui/render.py` | 기존 UT | FR-RPT-01~05 |
| FR-AUX-05 | A5 | §5 | `voice/`, `media/` | 기존 UT | FR-CALL, FR-UPL |
| FR-AUX-06 | A1~A2 | | `prompts/persona.md` | 축 8 | |

---

## 3. 비기능 요구사항

| SRS | 설계 | 테스트 |
|---|---|---|
| NFR-PRIV-01~03 | `store/db.py`, `safety/masking.py`, `voice/stt.py` | 안전 게이트 개인정보·데이터 무결성 |
| NFR-PRIV-04 | `.gitignore` | 커밋 전 `sk-ant-` 검사 |
| NFR-PERF-01, 02 | §3 턴 흐름 | 시연 측정 (미측정) |
| NFR-COST-01 | `config.yaml` 단가 | `companion_run.py` 1턴 비용 |
| NFR-MNT-01~03 | `llm/client.py`, `config.yaml`, `tests/eval/` | 기존 UT, 평가 로그 |

---

## 4. 빈 연결

- FR-REL-04, FR-AUTO-03, FR-SAFE-04: 설계·테스트 없음 (P5 이후)
- NFR-PERF: 소절이 기준으로 다시 재지 않음

---

## 변경 이력

| 버전 | 일시 | 내용 | 작성자 |
|---|---|---|---|
| v0.1 | 2026-12-14 01:58 | 최초 작성 | Claude Code |
