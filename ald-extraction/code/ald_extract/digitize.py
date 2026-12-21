"""색으로 점을 찾아 좌표로 바꾸는 CPU 전용 디지타이저 (GPU·외부 API 불필요).

비전 모델은 '무엇이 어떤 계열인지'는 잘 읽지만 점 위치는 부정확할 수 있다. 그래서 역할을 나눈다.
  1) 사람 또는 비전 모델: 축 눈금 2개씩의 픽셀 위치와 값, 계열별 색을 정한다.
  2) 이 코드: 같은 색 덩어리의 중심을 구해 실제 좌표로 바꾼다.
색이 겹치거나 흑백 그림, 선만 있는 그래프에는 쓸 수 없다."""
import math
from collections import deque
from dataclasses import dataclass

import numpy as np
from PIL import Image

from .schema import FigurePoint


@dataclass
class Axis:
    """눈금 두 개로 축을 보정한다. p는 픽셀, v는 눈금 값."""
    p0: float
    v0: float
    p1: float
    v1: float
    log: bool = False

    def value(self, p: float) -> float:
        a, b = (math.log10(self.v0), math.log10(self.v1)) if self.log else (self.v0, self.v1)
        v = a + (p - self.p0) * (b - a) / (self.p1 - self.p0)
        return 10 ** v if self.log else v


def blobs(img: Image.Image, rgb: tuple[int, int, int], tol: int = 40, min_px: int = 20) -> list[tuple[float, float, int]]:
    """rgb와 비슷한 색 덩어리의 (중심 x, 중심 y, 픽셀 수). 중심은 외곽 상자의 가운데(선이 점을 가려도 덜 흔들림)."""
    a = np.asarray(img.convert("RGB")).astype(int)
    m = np.abs(a - np.array(rgb)).max(axis=2) <= tol
    # 맞춤선이 점을 둘로 가를 수 있어 1픽셀 틈을 메운다
    g = m.copy()
    for d in (1, 2):
        g[d:] |= m[:-d]; g[:-d] |= m[d:]
    seen, out = np.zeros_like(g), []
    for y, x in zip(*np.nonzero(m)):
        if seen[y, x]:
            continue
        q, pts = deque([(y, x)]), []
        seen[y, x] = True
        while q:
            r, c = q.popleft()
            if m[r, c]:
                pts.append((r, c))
            for r2, c2 in ((r + 1, c), (r - 1, c), (r, c + 1), (r, c - 1)):
                if 0 <= r2 < g.shape[0] and 0 <= c2 < g.shape[1] and g[r2, c2] and not seen[r2, c2]:
                    seen[r2, c2] = True
                    q.append((r2, c2))
        if len(pts) >= min_px:
            p = np.array(pts)
            out.append(((p[:, 1].min() + p[:, 1].max()) / 2, (p[:, 0].min() + p[:, 0].max()) / 2, len(pts)))
    return out


def digitize(img: Image.Image, x: Axis, y: Axis, rgb: tuple[int, int, int],
             exclude: list[tuple[float, float, float, float]] = (), tol: int = 40, min_px: int = 20) -> list[FigurePoint]:
    """exclude: 범례처럼 빼야 할 상자 [(x0, y0, x1, y1), ...] (픽셀)."""
    pts = []
    for px, py, _ in blobs(img, rgb, tol, min_px):
        if any(a <= px <= c and b <= py <= d for a, b, c, d in exclude):
            continue
        pts.append(FigurePoint(x=x.value(px), y=y.value(py)))
    return sorted(pts, key=lambda p: p.x)
