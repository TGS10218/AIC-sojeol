# 되풀이하지 않는 말투와 지난 일 다시 묻기: 연구 5건

| 항목 | 내용 |
|---|---|
| 읽은 시각 | 2026-12-24 (1절·2절은 16:38 전, 3~5절은 16:44~16:47) |
| 읽은 방식 | 1절은 원문의 필요한 절, 2~4절은 초록, 5절은 초록과 원문 서론·결론 |
| 쓰는 곳 | [TS](../../doc_dev/05.TS/TS_sojeol.md) §7-6(말버릇), [Model Spec](../../doc_dev/03.SPEC/MODEL_SPEC_sojeol.md) §3-3(먼저 말 걸기), `src/sojeol/llm/client.py`, `src/sojeol/analysis/plans.py` |

## 1. 무작위 낱말을 넣으면 답이 다양해짐
- 출처: Agrawal, Goyal 2026, "Addressing LLM Diversity by Infusing Random Concepts". https://arxiv.org/html/2601.18053v1
- 지시문 앞에 주제와 상관없는 무작위 낱말을 넣자 서로 다른 답이 늘어남. Gemma3:4b는 순서를 정한 목록에서 22개가 32개로, 순서 없는 목록에서 18개가 35개로 늘어남
- 한계: "목록 만들기" 과제로만 실험함. 대화 말투는 다루지 않음

## 2. 모델은 규칙을 배우는 대신 예문을 베끼기도 함
- 출처: Ali 외 2024, "Mitigating Copy Bias in In-Context Learning through Neuron Pruning". https://arxiv.org/abs/2410.01288
- 예문에서 규칙을 익히지 않고 예문의 답을 그대로 옮기는 현상을 "copying bias"로 부름
- 한계: 초록만 읽음. 작은 모델에서 더 심한지는 확인 필요

## 3. 이어 묻는 질문은 호감을 높임
- 출처: Yeomans, Brooks, Huang, Minson, Gino 2019, "It helps to ask: The cumulative benefits of asking follow-up questions", J Pers Soc Psychol 117(6): 1139-1144. https://pubmed.ncbi.nlm.nih.gov/31714109/
- 상대의 말에 이어서 묻는 질문을 많이 한 사람이 더 호감을 얻음 (처음 만난 사람끼리의 대화 실험 2건, 소개팅 관찰 1건)
- 한계: 사람끼리의 대화임. 초록만 읽음. 이 글은 다른 연구자의 비판(Kluger, Malloy 2019)에 원저자가 답한 것이고, 비판 글은 읽지 않음

## 4. 지난 대화를 기억하는 챗봇은 친숙하게 느껴짐
- 출처: Jo, Jeong, Park, Epstein, Kim 2024, "Understanding the Impact of Long-Term Memory on Self-Disclosure with Large Language Model-Driven Chatbots for Public Health Intervention", CHI '24. https://arxiv.org/abs/2402.11353
- 전화 안부 챗봇 CareCall의 통화 기록 1,252건과 사용자 9명 면담. 장기 기억이 친숙함을 주어 챗봇을 좋게 보게 함
- 만성 질환과 사생활을 기억해 꺼내는 것은 어려운 문제로 남음. 어떤 주제를 기억할지 신중히 정하라고 권함
- 한계: 초록만 읽음

## 5. 정확한 기억도 꺼내지 말아야 할 때가 있음
- 출처: Guo, He, Quan 2026, "Before Bringing It Up: When and How AI Companions Should Use Memory". https://arxiv.org/html/2610.09470v2
- 사용자 면담에서 구체적으로 이어 묻는 것은 좋아했고, 철 지난 걱정·되풀이되는 개인사·묻지 않은 감정 해석은 싫어함
- 기억을 쓰기 전에 볼 다섯 가지: 아직 맞는가, 허락한 범위인가, 도움이 되는가, 지금 꺼낼 이유가 있는가, 어디까지 말할 것인가
- 한계: 심사 전 논문. 면담 14명, 효과는 사람이 아니라 AI 채점으로 잼

## 소절이 관련
- 말버릇(1·2): 시트에 있던 음악 말 예문을 지우고, 코드가 음악 말을 매번 하나만 무작위로 골라 시트에 넣음
- 일정 다음 날 묻기(3·4·5): 사용자가 말한 일정이 지난 뒤 한 번만 묻고, 3일이 지나면 묻지 않음. 건강·슬픈 일은 꺼내지 않음. 기억 화면에서 볼 수 있고 지울 수 있음. 결과나 기분을 짐작해 말하지 않음
- 다섯 연구 모두 소절이와 조건이 달라 효과의 증거가 아니라 설계의 근거로만 씀
