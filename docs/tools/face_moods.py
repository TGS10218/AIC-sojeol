"""확정 그림에서 소절이 표정 그림을 만듦 (같은 인물 유지, 새로 그리지 않음). 감정 6가지 x 변형 8가지.

실행: uv run python docs/tools/face_moods.py [미리보기.webp]
결과: src/sojeol/ui/assets/face_<상태>_<1~8>.webp. 작업실 그림과 크기가 같고 얼굴 밖은 투명해서, 화면에서 그대로 겹치면 맞음
변형 1~4는 잔잔한 표정, 5~8은 뚜렷한 표정. 듣는 중 1은 원래 그림이라 파일이 없음

움직이는 방법 (근거: docs/ref/sources/intl_facial_expression.md)
- 점을 따로 옮기지 않고 얼굴 근육 단위(FACS의 AU)로 함께 움직임. 웃음은 입꼬리(12)와 볼·눈 둘레(6)가 늘 같이 움직임
- 가로·세로를 얼굴이 기운 각도에 맞춰 재서 양쪽 입꼬리가 같은 높이로 올라감. 한쪽만 올라가면 썩은 미소로 보임
- 웃는 입은 입꼬리만 당기지 않고 입술 선 전체를 둥근 곡선에 맞춤. 입꼬리만 당기면 V자로 꺾여 썩은 미소로 보임 (v0.22.3까지의 문제)
- 웃을 때 고개는 덜 기운 쪽으로만 돌리고, 눈은 가늘게 뜨지 않고, 눈썹 안쪽을 조금 올려 온화하게 함
- 눈꺼풀은 눈동자를 누르지 않고 위를 덮음
- 입꼬리가 올라가면 그 힘에 밀려 볼살과 얼굴 윤곽이 함께 올라가고, 광대가 도톰해지고, 콧방울은 살짝 벌어지고, 턱은 조금 당겨짐
- 팔자주름은 그리지 않고, 원래 그림에 있던 옅은 그늘도 폄. 대신 볼은 발그레하게, 눈동자의 빛은 또렷하게 함 (사용자 지시)
- 웃을 때 아래 눈꺼풀은 가운데만 둥글게 오르고 눈꼬리는 볼과 함께 살짝 오름. 입술은 옆으로 늘어난 만큼 얇아짐
"""
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "docs/ref/cha/watermarked_img_6480325412283773695.png"
OUT = ROOT / "src/sojeol/ui/assets"
BOX, HEAD, K = (604, 196, 760, 348), (578, 116, 798, 378), 3  # 얼굴 둘레, 고개를 움직일 때의 머리 둘레 (원본 픽셀), 키워서 옮기는 배수
TILT = np.deg2rad(6.5)  # 원래 그림에서 얼굴이 기운 각도

# 원본에서 잰 선 (x, y). 위: 속눈썹 윗선, 아래: 아래 눈꺼풀 선. 왼쪽·오른쪽은 보는 사람 기준
EYES = [([(631, 242.3), (633, 240.6), (638, 238.6), (643, 238.4), (648, 240), (652, 244), (654.4, 248)],
         [(631, 242.8), (634, 245.3), (638, 248), (643, 249.6), (648, 249.8), (654.4, 248.4)]),
        ([(686.6, 252.6), (690, 249.2), (694, 246), (699, 244.2), (704, 244.4), (709, 246), (714, 249.4), (718, 252.6)],
         [(686.6, 252.9), (691, 253.2), (696, 255.2), (702, 255.8), (708, 254.8), (714, 253.4), (718, 252.8)])]
LIP = [(644, 304.6), (648, 306.6), (653, 307.9), (658, 309), (663, 310), (668, 310.5), (674, 310.9), (680, 311), (688, 310.6)]
MID = 662  # 입 가운데 (인중 아래). 얼굴이 옆으로 조금 돌아 있어 왼쪽 절반이 더 좁음
LIP_TOP = [(644, 304.4), (650, 303), (656.5, 301.5), (662, 303.3), (669, 302), (679, 306.6), (688, 310.2)]  # 윗입술 위쪽 가장자리
LIP_BOTTOM = [(644, 305), (650, 313), (656, 317), (666, 320.3), (676, 317.6), (684, 313), (688, 311)]  # 아랫입술 아래쪽 가장자리
FOLDS = [[(648, 287), (642, 293), (638, 301), (640, 311)], [(690, 288), (697, 298), (699, 308), (694, 318)]]  # 팔자주름이 생기는 자리: 매끈하게 폄
BLUSH = [(633, 275, 9, 7), (708, 280, 14, 9)]  # 웃을 때 발그레해지는 볼
PUFF = [(635, 280, 10, 9), (708, 285, 15, 11)]  # 웃을 때 밀려 올라온 살로 도톰해지는 광대
SPARKLE = [(644.4, 241.2, 646, 246.4), (699, 247.4, 701, 252.4)]  # 눈동자에 원래 맺힌 빛, 그 맞은편 아래
# 근육 단위마다 함께 움직이는 점: (x, y, 가로로 퍼지는 폭, 세로로 퍼지는 폭, 가로 이동, 세로 이동). 이동은 얼굴 기준 픽셀, 아래가 +
AU = {
    1: [(653, 226, 10, 8, 0, -2), (686, 230, 10, 8, 0, -2.2)],  # 눈썹 안쪽 올림
    2: [(635, 222, 9, 8, 0, -1.9), (712, 230, 12, 8, 0, -2.2)],  # 눈썹 바깥쪽 올림
    4: [(653, 226, 9, 7, 1.2, 1.2), (686, 230, 9, 7, -1.5, 1.3)],  # 미간 모음
    6: [(632, 284, 10, 12, -.3, -1.7), (709, 289, 15, 12, .3, -1.9), (631, 243, 5, 5, 0, .5), (718, 253, 7, 5, 0, .6)],  # 볼 올림. 눈초리는 살짝 내려 순하게 (올리면 능글맞아 보임)
    12: [(633, 297, 11, 12, -.3, -1.2), (707, 303, 15, 13, .4, -1.3),  # 입꼬리에 밀려 올라가는 볼과 얼굴 윤곽. 입은 smile_line이 옮김
         (650, 286, 4, 4, -.4, -.2), (684, 289, 4, 4, .5, -.2), (662, 335, 14, 7, 0, -.4)],  # 콧방울, 턱
    15: [(645, 305, 8, 7, .3, 2), (688, 310.5, 9, 7, -.4, 1.9)],  # 입꼬리 내림
    17: [(665, 334, 13, 7, 0, -1.2), (664, 317, 12, 4, 0, -.7)],  # 턱 올림
    18: [(645, 305, 8, 7, 1.8, .2), (688, 310.5, 9, 7, -2.4, .2), (662, 302, 8, 3, 0, -.4), (664, 318, 10, 4, 0, .5)],  # 입술 모음
    24: [(661, 302.5, 12, 3, 0, 1), (664, 317.5, 13, 4, 0, -1.2)],  # 입술 다묾
}
# 숫자 키: 근육 단위의 세기 (둘이면 왼쪽·오른쪽). lid 윗눈꺼풀 내림, low 아래 눈꺼풀 올림, gaze 눈길 (가로, 세로), open 입 벌림,
# roll 고개 기울임(도), nod 고개 숙임. 단위는 픽셀
MOODS = {
    "listen": [{}, {12: .35, 6: .3, "low": .5}, {"lid": 1.2, "low": .6, 24: .3}, {"roll": -2.6}, {1: .5, 2: .5, "lid": -.2},
               {"roll": 2.6, 12: .3, 6: .2}, {"nod": 3, "lid": 1.2, "gaze": (0, .4)}, {12: .5, 6: .4, 1: .35, 2: .35, "low": .9, "nod": -1.5}],
    "smile": [{12: 1, 6: .9, 1: .6, 2: .4, "low": 2.7, "lid": -.3, "roll": 2}, {12: .95, 6: .9, 1: .7, 2: .4, "low": 2.7, "lid": -.2, "roll": 3.2},
              {12: 1.1, 6: 1, 1: .5, 2: .3, "low": 2.9, "lid": -.2, "roll": .8}, {12: 1, 6: .9, 1: .8, 2: .5, "low": 2.4, "lid": -.2, "roll": 1.5, "nod": 2.5},
              {12: 1.2, 6: 1.1, 1: .9, 2: .6, "low": 3.1, "lid": -.4, "roll": 1.6}, {12: 1.25, 6: 1.1, 1: .9, 2: .9, "low": 2.5, "lid": -.6, "roll": 1.2},
              {12: 1.3, 6: 1.2, 1: .6, 2: .4, "low": 3.3, "lid": -.2, "roll": 2.8}, {12: 1.15, 6: 1.1, 1: .9, 2: .6, "low": 3.2, "lid": -.3, "roll": 3.2, "nod": 1.5}],
    "glad": [{12: .95, 6: .8, 1: .6, 2: .7, "low": 1.8, "lid": -.4, "roll": 1.5}, {12: 1, 6: .8, 1: .7, 2: .8, "low": 2, "lid": -.4, "nod": -2, "roll": 1},
             {12: 1, 6: .9, 1: .5, 2: .6, "low": 2.4, "lid": -.3, "roll": 3.2}, {12: 1, 6: .8, 1: 1.1, 2: 1.2, "low": 1.8, "lid": -.8, "roll": 1.5},
             {12: 1.2, 6: 1, 1: .9, 2: .9, "low": 2.5, "lid": -.5, "roll": 2}, {12: 1.2, 6: 1, 1: .9, 2: 1, "low": 2.4, "lid": -.5, "nod": -2, "roll": 1.8},
             {12: 1.25, 6: 1.1, 1: 1.3, 2: 1.4, "low": 2.2, "lid": -.9, "roll": 2}, {12: 1.2, 6: 1.1, 1: .8, 2: 1, "low": 2.9, "lid": -.4, "roll": 3}],
    "curious": [{1: .7, 2: .8, "lid": -.4}, {1: .7, 2: .8, "lid": -.5, "roll": -2.8}, {1: (-.2, 1), 2: (-.3, 1.7), 4: (.4, 0), "lid": (.5, -.6)},
                {1: .7, 2: .8, "lid": -.5, 12: .5, 6: .3}, {1: 1.2, 2: 1.3, "lid": -1.1, "open": 2.4},
                {1: 1, 2: 1.1, "lid": -.8, "gaze": (1.6, -.4), "roll": 2.8}, {1: 1.1, 2: 1.2, "lid": -.9, 18: .9, "nod": -2},
                {1: 1, 2: 1.1, "lid": -.8, 12: .5, 6: .4, "low": .6, "open": 1.8, "roll": -1.6}],
    "think": [{4: .5, "lid": 2.2, "gaze": (-1.2, 1.4)}, {4: .4, 18: .8, "lid": 1.6, "gaze": (-1, 1)}, {4: .4, 24: .6, "lid": .5, "gaze": (2.6, -.3)},
              {4: .3, 2: (0, .9), "lid": .4, "gaze": (-2.6, .1)}, {4: 1, 24: .8, "lid": 2.4, "gaze": (-1, 1.5), "nod": 2},
              {4: .7, 18: 1, "lid": -.2, "gaze": (2.4, -.8), "roll": 2.6}, {4: .8, 17: .6, "lid": 2.6, "gaze": (-1.4, 1.7), "roll": -2.8, "nod": 2},
              {4: .4, 1: .5, 2: .4, "lid": -.3, "gaze": (2, -1.1), "open": 1.8, "nod": -2}],
    "worry": [{1: 1, 4: .6, 15: .8, 24: .2, "low": .6, "lid": .3}, {1: 1, 4: .6, 15: .8, "low": .6, "lid": .3, "roll": -2.6},
              {1: 1.1, 4: .6, 15: .8, "lid": 2.2, "gaze": (-.8, 1.4), "nod": 2}, {1: .9, 4: .9, 15: .9, 24: .8, "low": .8, "lid": .3},
              {1: 1.5, 4: 1, 15: 1.1, "low": .9, "lid": .4}, {1: 1.4, 4: .9, 15: .8, "low": .6, "lid": 0, "open": 2.2},
              {1: 1.2, 4: 1.3, 15: 1, 17: .6, 24: .6, "low": 1.3, "lid": .4}, {1: 1.4, 4: .9, 15: 1.1, "low": .7, "lid": .4, "roll": 2.6, "nod": 1}],
}


def curve(points, x):
    px, py = np.array(points, float).T
    mid, half = px.mean(), np.ptp(px) / 2
    return np.polyval(np.polyfit((px - mid) / half, py, 4), np.clip((x - mid) / half, -1, 1))


def smooth(v):
    v = np.clip(v, 0, 1)
    return v * v * (3 - 2 * v)


def bump(x, y, cx, cy, rx, ry):
    return np.exp(-((x - cx) / rx) ** 2 - ((y - cy) / ry) ** 2)


def near(points, x, y):
    """꺾은선까지의 거리."""
    d = np.full(x.shape, 1e9)
    for (ax, ay), (bx, by) in zip(points, points[1:]):
        s = np.clip(((x - ax) * (bx - ax) + (y - ay) * (by - ay)) / ((bx - ax) ** 2 + (by - ay) ** 2), 0, 1)
        d = np.minimum(d, np.hypot(x - ax - s * (bx - ax), y - ay - s * (by - ay)))
    return d


def head(x, y, roll, nod):
    """고개. 목을 축으로 얼굴이 기울고, 머리카락 안에서 서서히 0이 되어 뒤의 나무 벽은 휘지 않음."""
    m = smooth((1.5 - np.hypot((x - 688) / 68, (y - 245) / 80)) / .5)
    a, dx, dy = np.deg2rad(roll) * m, x - 684, y - 372
    return x + dx - np.cos(a) * dx - np.sin(a) * dy, y + dy - np.cos(a) * dy + np.sin(a) * dx - nod * m


def smile_line(x, y, a):
    """온화한 미소의 입. 입꼬리만 잡아당기면 입이 V자로 꺾여 썩은 미소가 되므로, 입술 선 전체를 둥근 곡선에 맞춤.
    양쪽 입꼬리는 같은 높이. 입술은 통째로 움직이고 그 바깥 살은 서서히 따라옴. 돌려주는 값은 얼굴 기준 (가로, 세로) 이동."""
    line = np.interp(x, *np.array(LIP).T)
    u = (x - MID) / np.where(x < MID, MID - LIP[0][0], LIP[-1][0] - MID)  # 왼쪽 입꼬리 -1, 가운데 0, 오른쪽 입꼬리 1
    c = np.clip(u, -1, 1)
    now = (np.clip(x, LIP[0][0], LIP[-1][0]) - MID) * np.tan(np.deg2rad(7.5)) - (line - np.interp(MID, *np.array(LIP).T))  # 원래 그림에서 가운데보다 올라온 높이
    lift = min(1, a / .6) * ((2.7 + 2.6 * a) * np.abs(c) ** 2.1 - now)
    side, off = np.maximum(np.abs(u) - 1, 0) * 22 / 9, np.maximum(np.abs(y - line) - 4, 0) / 7
    g = np.exp(-(side ** 2 + off ** 2) / 2)
    return 1.8 * a * c * g, -lift * g


def muscles(x, y, mood):
    """옮긴 뒤의 자리에서 원래 자리를 거꾸로 찾음."""
    px, py = x, y
    for _ in range(7):
        dx = dy = 0
        if smile := mood.get(12, 0):
            fx, fy = smile_line(px, py, smile)
            dx, dy = fx * np.cos(TILT) - fy * np.sin(TILT), fx * np.sin(TILT) + fy * np.cos(TILT)
        for n in AU.keys() & mood.keys():
            for i, (cx, cy, rx, ry, fx, fy) in enumerate(AU[n]):
                a = mood[n][i] if isinstance(mood[n], tuple) else mood[n]
                g = a * np.exp(-((px - cx) / rx) ** 2 / 2 - ((py - cy) / ry) ** 2 / 2)
                dx = dx + g * (fx * np.cos(TILT) - fy * np.sin(TILT))
                dy = dy + g * (fx * np.sin(TILT) + fy * np.cos(TILT))
        if 6 in mood:
            for cx, cy, rx, ry in PUFF:
                g = .13 * mood[6] * np.exp(-((px - cx) / rx) ** 2 / 2 - ((py - cy) / ry) ** 2 / 2)
                dx, dy = dx + g * (px - cx), dy + g * (py - cy)
        px, py = x - dx, y - dy
    return px, py


def eyes(x, y, lid, low, gaze):
    """눈마다 눈 안, 윗눈꺼풀, 아래 눈꺼풀을 따로 다룸."""
    sx, sy = x.copy(), y.copy()
    for (up, down), li in zip(EYES, lid if isinstance(lid, tuple) else (lid, lid)):
        u = np.clip((x - up[0][0]) / (up[-1][0] - up[0][0]), 0, 1)
        t = (4 * u * (1 - u)) ** .6  # 눈초리로 갈수록 덜 움직임
        top, bot = curve(up, x), curve(down, x)
        dl, dw = li * t, low * 4 * u * (1 - u)
        lash = top + 2 + dl  # 속눈썹 아랫선: 여기부터 눈 안
        inside = (y >= lash) & (y <= bot - dw) & (t > 0)
        sx, sy = np.where(inside, x - gaze[0] * t, sx), np.where(inside, np.maximum(y - gaze[1] * t, top + 1.6), sy)
        # 윗눈꺼풀: 속눈썹(top-.8 ~ top+2)은 그대로 옮기고, 쌍꺼풀(top-3.2)까지 살이 늘어나고, 그 위는 서서히 원래대로
        out = [top - 14, top - 3.2 + dl * .35, top - .8 + dl, lash]
        src = [top - 14, top - 3.2, top - .8, top + 2]
        for a in range(3):
            m = (y >= out[a]) & (y < out[a + 1]) & (t > 0) & ~inside
            sy = np.where(m, src[a] + (y - out[a]) * (src[a + 1] - src[a]) / np.maximum(out[a + 1] - out[a], .01), sy)
        # 아래 눈꺼풀: 선은 그대로 올리고 그 아래 14픽셀에 걸쳐 원래대로
        below = (y > bot - dw) & (y > lash) & (t > 0)
        sy = np.where(below, y + dw * np.clip(1 - (y - bot - 1.5) / 14, 0, 1), sy)
    return sx, sy


def thin(x, y, smile):
    """웃으면 입이 옆으로 늘어나는 만큼 입술이 얇아짐. 입술 선 쪽으로 모으고, 그 바깥 살은 서서히 원래대로."""
    line, top, bot = (np.interp(x, *np.array(c).T) for c in (LIP, LIP_TOP, LIP_BOTTOM))
    d, up = np.abs(y - line), y < line
    h = np.maximum(np.where(up, line - top, bot - line), .3)
    s, rest = 1 - smile * np.where(up, .13, .09), np.where(up, 8, 12)
    src = np.where(d < h * s, d / s, h + (d - h * s) * rest / (h + rest - h * s))
    return np.where(d < h + rest, np.where(up, line - src, line + src), y)


def part(x, y, size):
    """입술 선을 따라 위아래로 벌림. 원래 자리와, 입 안의 세로 위치와 벌어진 폭을 돌려줌."""
    line = np.interp(x, *np.array(LIP).T)
    u = np.clip((x - LIP[0][0]) / (LIP[-1][0] - LIP[0][0]), 0, 1)
    gap = size * (4 * u * (1 - u)) ** 1.15
    top, bot = line - gap * .3, line + gap * .7
    v = (y - top) / np.maximum(gap, .01)
    up = y + gap * .3 * np.clip(1 - (top - y) / 9, 0, 1)
    down = y - gap * .7 * np.clip(1 - (y - bot) / 30, 0, 1)
    return np.where(y <= top, up, np.where(y >= bot, down, line)), v, gap


def skin(zoom, x, y):
    """입술·코·머리카락을 뺀 피부만으로 흐린 그림과, 팔자주름 자리를 펼 세기. 잔 피부 결은 남김."""
    a = np.asarray(zoom, "float32")
    line = [np.interp(x, *np.array(c).T) for c in (LIP_TOP, LIP_BOTTOM)]
    gap = np.maximum(np.maximum(line[0] - y, y - line[1]), np.maximum(LIP[0][0] - x, x - LIP[-1][0]))  # 입술까지의 거리
    nose = 1 - smooth((np.hypot((x - 667) / 19, (y - 279) / 14) - 1) * 4)
    ok = smooth((gap - .8) / 1.6) * (1 - nose) * smooth((a.mean(-1) - 38) / 20)
    blur = lambda v, size: np.asarray(Image.fromarray(np.clip(v, 0, 255).round().astype("uint8")).filter(ImageFilter.GaussianBlur(size * K)), "float32")
    flat = blur(a * ok[..., None], 5) / np.maximum(blur(ok * 255, 5) / 255, .02)[..., None]
    fold = np.maximum.reduce([np.exp(-(near(f, x, y) / 6) ** 4) for f in FOLDS] + [.65 * smooth(1.6 * bump(x, y, cx, cy, rx * 1.35, ry * 1.4)) for cx, cy, rx, ry in BLUSH])
    tip = .95 * sum(bump(x, y, cx, cy, 3, 2.6) for cx, cy in ((642.2, 303.6), (690.2, 310.3)))  # 입꼬리 끝의 뾰족한 검은 선과 보조개 같은 점. 한쪽 보조개는 비웃음으로 읽힘
    return flat + (a - blur(a, 1.2)) * .35, np.maximum(fold * ok, tip)


def sample(a, x, y, x0, y0):
    x, y = np.clip((x - x0 + .5) * K - .5, 0, a.shape[1] - 1.001), np.clip((y - y0 + .5) * K - .5, 0, a.shape[0] - 1.001)
    i, j = x.astype(int), y.astype(int)
    fx, fy = (x - i)[..., None], (y - j)[..., None]
    return (a[j, i] * (1 - fx) + a[j, i + 1] * fx) * (1 - fy) + (a[j + 1, i] * (1 - fx) + a[j + 1, i + 1] * fx) * fy


def face(im: Image.Image, mood: dict) -> Image.Image:
    box = HEAD if mood.get("roll") or mood.get("nod") else BOX
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    zoom = im.crop(box).resize((w * K, h * K), Image.Resampling.LANCZOS)
    gy, gx = np.mgrid[0:h * K, 0:w * K]
    x, y = (x0 + (gx + .5) / K - .5).astype("float32"), (y0 + (gy + .5) / K - .5).astype("float32")
    px, py = muscles(*head(x, y, mood.get("roll", 0), mood.get("nod", 0)), mood)
    size, smile, low = mood.get("open", 0), mood.get(12, 0), mood.get("low", 0)
    if smile > 0:
        py = thin(px, py, smile)
    if size:
        py, v, gap = part(px, py, size)
    sx, sy = eyes(px, py, mood.get("lid", 0), low, mood.get("gaze", (0, 0)))
    out = sample(np.asarray(zoom, "float32"), sx, sy, x0, y0)
    moved = np.hypot(sx - x, sy - y)
    if size:  # 살짝 벌어진 입술 사이의 어두운 틈. 이는 그려 넣으면 오려 붙인 것처럼 보여서 그리지 않음
        inside = (v > 0) & (v < 1) & (gap > .15)
        out = np.where(inside[..., None], [100, 45, 34.], out)
        moved = np.maximum(moved, inside)
    if smile > .25:  # 팔자주름 자리를 펴고, 볼은 발그레하게, 눈은 반짝이게
        f = min(1, smile)
        flat, fold = skin(zoom, *np.meshgrid(x[0], y[:, 0]))
        a = f * sample(np.dstack([fold] * 3), sx, sy, x0, y0)
        out = out * (1 - a) + sample(flat, sx, sy, x0, y0) * a
        # 입술 사이의 검은 선은 입꼬리로 갈수록 옅게. 끝까지 또렷하면 그려 넣은 듯 날카로움
        end = sum(bump(sx, sy, cx, cy, 6, 2.6) for cx, cy in ((645.5, 305), (686.5, 310.8)))[..., None] * f * .6
        out = out + np.maximum(sample(flat, sx, sy, x0, y0) * [.8, .62, .56] - out, 0) * end
        moved = np.maximum(moved, end[..., 0])
        blush = sum(bump(px, py, *c) for c in BLUSH)
        glow = sum(bump(px, py, cx + 1, cy - 4, rx, ry * .7) for cx, cy, rx, ry in PUFF)  # 도톰해진 볼 위쪽에 닿는 빛
        out = out * (1 + f * (blush[..., None] * [.016, -.002, .004] + glow[..., None] * .03))
        for hx, hy, gx_, gy_ in SPARKLE:
            out = out + f * (70 * bump(sx, sy, hx, hy, 1.3, 1.2) + 16 * bump(sx, sy, gx_, gy_, 2.6, 1.2))[..., None] * [1, .96, .9]
            moved = np.maximum(moved, bump(sx, sy, hx, hy, 4, 5))
        moved = np.maximum.reduce([moved, a[..., 0], blush / 2, glow / 2])
    if low > .8:  # 아래 눈꺼풀이 도톰해지는 빛과 그 아래 그늘
        for up, down in EYES:
            u = np.clip((px - up[0][0]) / (up[-1][0] - up[0][0]), 0, 1)
            d = sy - curve(down, px)
            b = (4 * u * (1 - u)) ** .8 * (.06 * np.exp(-((d - 3) / 1.7) ** 2) - .055 * np.exp(-((d - 7) / 2) ** 2)) * min(1.3, low / 2.4)
            out = out * (1 + b[..., None] * [1, 1.05, 1.1])
            moved = np.maximum(moved, np.abs(b) * 5)
    if (knit := np.max(mood.get(4, 0))) > .3:  # 미간의 옅은 주름
        g = bump(px, py, 666, 231, 1.6, 5) + bump(px, py, 674, 232, 1.6, 5)
        out = out * (1 - .07 * knit * g[..., None] * [.8, 1, 1.1])
        moved = np.maximum(moved, g / 2)
    small = Image.fromarray(np.clip(out, 0, 255).round().astype("uint8")).resize((w, h), Image.Resampling.LANCZOS)
    # 움직인 곳만 덮어, 나머지 피부 결은 원본 그대로 둠
    a = np.asarray(Image.fromarray((np.clip(moved / .25, 0, 1) * 255).astype("uint8")).resize((w, h), Image.Resampling.BOX), float)
    edge = np.minimum.reduce([gx, gy, w * K - 1 - gx, h * K - 1 - gy])[::K, ::K] / K
    res = im.copy()
    res.paste(small, (x0, y0))
    alpha = Image.new("L", im.size)
    alpha.paste(Image.fromarray((a * np.clip(edge / 8, 0, 1)).round().astype("uint8")), (x0, y0))
    res.putalpha(alpha)
    return res


def make(job: tuple[str, int]) -> Image.Image:
    """표정 그림 한 장을 저장하고, 작업실 그림에 겹친 모습을 돌려줌."""
    name, i = job
    im = Image.open(SRC).convert("RGB")
    if MOODS[name][i]:
        layer = face(im, MOODS[name][i])
        layer.save(OUT / f"face_{name}_{i + 1}.webp", quality=94, method=4)
        im.paste(layer, mask=layer)
    return im


def main(preview: str | None = None) -> None:
    jobs = [(name, i) for name in MOODS for i in range(8)]
    with ProcessPoolExecutor(6) as pool:
        shots = list(pool.map(make, jobs))
    if preview:
        crop = (592, 130, 782, 350)
        tw, th = crop[2] - crop[0], crop[3] - crop[1]
        sheet = Image.new("RGB", (tw * 8, th * len(MOODS)))
        for n, s in enumerate(shots):
            sheet.paste(s.crop(crop), (n % 8 * tw, n // 8 * th))
        d = ImageDraw.Draw(sheet)
        for n, (name, i) in enumerate(jobs):
            d.text((n % 8 * tw + 5, n // 8 * th + 4), f"{name} {i + 1}", fill="white")
        sheet.save(preview, quality=88)


if __name__ == "__main__":
    main(*sys.argv[1:2])
