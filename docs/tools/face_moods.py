"""확정 그림에서 소절이 표정 그림을 만듦: 눈썹·눈꺼풀·눈동자·입꼬리만 몇 픽셀 옮김 (같은 인물 유지, 새로 그리지 않음).

실행: uv run python docs/tools/face_moods.py [미리보기.png]
결과: src/sojeol/ui/assets/face_<상태>.webp. 작업실 그림과 크기가 같고 얼굴 밖은 투명해서, 화면에서 그대로 겹치면 맞음
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "docs/ref/cha/watermarked_img_6480325412283773695.png"
OUT = ROOT / "src/sojeol/ui/assets"
BOX, STEP = (600, 190, 760, 350), 4  # 얼굴 둘레 (원본 픽셀)

# 옮길 점: (x, y, 가로로 퍼지는 폭, 세로로 퍼지는 폭). 왼쪽·오른쪽은 보는 사람 기준
P = {"brow_l_in": (655, 226, 9, 7), "brow_l_out": (636, 222, 9, 7), "brow_r_in": (686, 230, 9, 7), "brow_r_out": (711, 229, 11, 7),
     "lid_l": (643, 239, 9, 4), "lid_r": (702, 245, 11, 4), "low_l": (643, 251, 9, 4), "low_r": (702, 256, 11, 4),
     "iris_l": (646, 244, 5, 5), "iris_r": (701, 250, 5, 5),
     "mouth_l": (646, 305, 8, 7), "mouth_r": (687, 311, 9, 7), "lip": (663, 311, 11, 7),
     "cheek_l": (635, 285, 11, 12), "cheek_r": (706, 291, 14, 12)}
# 상태: {점: (가로, 세로)} 픽셀. 세로는 아래가 +
MOODS = {
    "smile": {"mouth_l": (-3.2, -4.2), "mouth_r": (4, -4.4), "lip": (0, 1.2), "low_l": (0, -1.8), "low_r": (0, -2), "cheek_l": (-.6, -2.4),
              "cheek_r": (.8, -2.6), "lid_l": (0, .8), "lid_r": (0, .8), "brow_l_out": (0, -.8), "brow_r_out": (0, -.8)},
    "glad": {"mouth_l": (-1.8, -2.4), "mouth_r": (2.2, -2.6), "lip": (0, .6), "low_l": (0, -1), "low_r": (0, -1.1), "cheek_l": (0, -1.2),
             "cheek_r": (0, -1.4), "brow_l_in": (0, -1.6), "brow_l_out": (0, -1.6), "brow_r_in": (0, -1.6), "brow_r_out": (0, -1.6)},
    "curious": {"brow_l_in": (0, -2.4), "brow_l_out": (0, -2.4), "brow_r_in": (0, -4), "brow_r_out": (0, -5), "lid_l": (0, -1.6),
                "lid_r": (0, -2), "mouth_l": (1.6, -.6), "mouth_r": (-1.6, -1.6), "lip": (0, .8)},
    "think": {"lid_l": (0, 4.6), "lid_r": (0, 5), "iris_l": (-1.4, 1.6), "iris_r": (-.8, 1.6), "low_l": (0, .8), "low_r": (0, .8),
              "brow_l_in": (0, -.8), "brow_l_out": (0, -.8), "brow_r_in": (0, -.8), "brow_r_out": (0, -.8), "mouth_l": (.6, -.6), "mouth_r": (-.8, -.8)},
    "worry": {"brow_l_in": (1, -3.4), "brow_r_in": (-1, -3.6), "brow_l_out": (0, 1.4), "brow_r_out": (0, 1.6), "lid_l": (0, .8),
              "lid_r": (0, .8), "mouth_l": (.8, 1.4), "mouth_r": (-.8, 1.6), "lip": (0, -.5)},
}


def warp(im: Image.Image, moves: dict) -> Image.Image:
    def back(x, y):  # 결과의 (x, y)에 올 원본 자리
        dx = dy = 0.0
        for name, (mx, my) in moves.items():
            px, py, sx, sy = P[name]
            w = np.exp(-((x - px - mx) / sx) ** 2 / 2 - ((y - py - my) / sy) ** 2 / 2)
            dx, dy = dx + w * mx, dy + w * my
        return x - dx, y - dy
    x0, y0, x1, y1 = BOX
    mesh = [((x, y, x + STEP, y + STEP), (*back(x, y), *back(x, y + STEP), *back(x + STEP, y + STEP), *back(x + STEP, y)))
            for x in range(x0, x1, STEP) for y in range(y0, y1, STEP)]
    return im.transform(im.size, Image.Transform.MESH, mesh, Image.Resampling.BICUBIC)


def main(preview: str | None = None) -> None:
    im = Image.open(SRC).convert("RGB")
    w, h = im.size
    x0, y0, x1, y1 = BOX
    yy, xx = np.mgrid[0:h, 0:w]
    r = np.hypot((xx - (x0 + x1) / 2) / ((x1 - x0) / 2), (yy - (y0 + y1) / 2) / ((y1 - y0) / 2))
    mask = Image.fromarray((np.clip((1 - r) / .12, 0, 1) * 255).astype("uint8"))  # 가장자리는 원본으로 부드럽게
    shots = [im]
    for name, moves in MOODS.items():
        face = im.copy()  # 투명한 자리의 색도 원본으로: 가장자리가 어두워지지 않게
        face.paste(warp(im, moves).crop(BOX), BOX[:2])
        face.putalpha(mask)
        face.save(OUT / f"face_{name}.webp", quality=90, alpha_quality=90, method=6)
        shot = im.copy()
        shot.paste(face, mask=face)
        shots.append(shot)
    if preview:
        crop, k = (585, 120, 785, 350), 2
        tw, th = (crop[2] - crop[0]) * k, (crop[3] - crop[1]) * k
        sheet = Image.new("RGB", (tw * 3, th * 2))
        for i, s in enumerate(shots):
            sheet.paste(s.crop(crop).resize((tw, th), Image.Resampling.LANCZOS), (i % 3 * tw, i // 3 * th))
        sheet.save(preview)


if __name__ == "__main__":
    main(*sys.argv[1:2])
