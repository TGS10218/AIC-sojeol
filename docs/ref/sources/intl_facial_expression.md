# 자연스러운 웃음과 걱정하는 얼굴: 연구 3건과 FACS 안내

| 항목 | 내용 |
|---|---|
| 읽은 시각 | 2026-12-24 (첫 조사 10:53~11:13 사이, 아래 문장은 11:14~11:16에 원문에서 다시 확인) |
| 읽은 방식 | 원문 (논문 두 편은 필요한 절만, 안내 글과 기사는 해당 문장) |
| 쓰는 곳 | [DESIGN](../../doc_dev/08.DESIGN/DESIGN_sojeol.md) §2-2, `docs/tools/face_moods.py` |

## 1. 웃음이 웃음으로 보이는 조건
- 출처: Helwig, Sohre, Ruprecht, Guy, Lyford-Pike 2017, "Dynamic properties of successful smiles", PLOS ONE 12(6): e0179708. https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0179708
- 좋은 평가를 받은 웃음은 입 각도가 약 13~17°, 입이 벌어진 폭이 두 눈동자 사이 거리의 약 55~62%. 가장 좋은 웃음의 조합은 여러 가지임
- 웃음이 행복 아닌 감정으로 읽힐 때 가장 많은 것이 경멸이고, 각도와 폭이 둘 다 작은 웃음에서 비율이 가장 컸음
- 좌우가 움직이는 시간이 25~100ms 어긋나면 평가가 오르고, 125ms 이상이면 떨어짐
- 한계: 입 모양만 바꾼 컴퓨터 얼굴로 실험함. 눈은 다루지 않음. 폭을 재는 방법이 소절이 그림과 달라 폭 수치는 기준으로 쓰지 않음

## 2. 좌우가 다른 얼굴은 덜 진심으로 보임
- 출처: Delor, D'Hondt, Philippot 2021, "The Influence of Facial Asymmetry on Genuineness Judgment", Frontiers in Psychology 12: 727446. https://www.frontiersin.org/articles/10.3389/fpsyg.2021.727446/full
- 좌우가 같은 얼굴이 다른 얼굴보다 더 진심으로 보임. 행복한 얼굴의 점수는 좌우가 같을 때 4.343, 오른쪽만 표정이 있을 때 3.464

## 3. 표정마다 함께 움직이는 근육 (FACS)
- 출처: iMotions, "Facial Action Coding System (FACS) - A Visual Guidebook". https://imotions.com/blog/learning/research-fundamentals/facial-action-coding-system/ (회사의 안내 글, 연구 논문 아님)
- 행복: 볼 올림(6) + 입꼬리 당김(12)
- 슬픔: 눈썹 안쪽 올림(1) + 눈썹 내림(4) + 입꼬리 내림(15)
- 경멸: 입꼬리 당김(12) + 보조개(14)가 얼굴 한쪽에만

## 4. 연민의 얼굴
- 출처: Dacher Keltner 2004, "The Compassionate Instinct", Greater Good Magazine. https://greatergood.berkeley.edu/article/item/the_compassionate_instinct (연구자가 쓴 기사, Nancy Eisenberg의 연구를 소개)
- 연민에는 특별한 표정이 있고, 비스듬한 눈썹과 걱정 어린 눈길이 특징

## 소절이 관련
- 웃음: 입꼬리(12)와 볼·아래 눈꺼풀(6)을 늘 함께, 좌우를 같은 높이로. 한쪽 입꼬리만 올리는 그림은 만들지 않음
- 걱정: 눈썹 안쪽을 올리고(1) 살짝 모으며(4) 입의 웃음기를 뺌(15). 눈길은 사용자 쪽
- 읽지 못해 쓰지 않은 자료: 눈이 함께 웃는 미소(뒤셴 미소)를 다룬 논문 여러 편 (사이트가 자동 접속을 막음). "눈이 웃어야 진짜로 보인다"는 연구 근거는 확인 필요
