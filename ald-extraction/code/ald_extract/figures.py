"""그림 → 수치. 자체 호스팅 비전 모델을 같은 그림에 N회 반복 호출하고,
점별 중앙값으로 병합, 반복 간 편차를 불확실성(spread)으로 저장한다.
비전 모델 출력은 '근거가 약한 파생 증거'이므로 verify 단계에서 반드시 교차 확인한다."""
import statistics
from collections import defaultdict

from .llm import LLM, image_message, parse_json
from .parse import FigureCrop
from .schema import FigureData, FigurePoint, FigureSeries

PROMPT = """이 그림은 ALD 논문의 Figure입니다. 캡션: "{caption}"
그림을 패널(a, b, ...)로 나누고, 아래 순서로 읽은 뒤 JSON만 출력하세요 (설명 금지).
순서: 1) 패널 종류 구분 2) 축 이름·단위·눈금·로그 여부 3) 범례와 기호 연결 4) 점 읽기 5) 경향 6) 못 읽은 것
{{"panels": [{{
  "panel": "a" 또는 "",
  "kind": "data" | "image" | "schematic",
  "chart_type": str,
  "x_label": str, "x_unit": str, "x_scale": "linear" | "log" | "category", "x_range": [최소, 최대],
  "y_label": str, "y_unit": str, "y_scale": "linear" | "log" | "category", "y_range": [최소, 최대],
  "series": [{{"name": 범례 그대로, "condition": str, "marker": "색+모양", "y_offset": 숫자,
              "points": [[x, y] 또는 [x, y, 오차], ...]}}],
  "trend": str, "unreadable": [str]}}]}}
규칙:
- SEM/TEM/AFM 사진은 kind="image", 장치 그림은 "schematic". 이 둘은 series를 []로 둡니다.
- 숫자 축 그래프(XRD, XPS, FTIR 스펙트럼 포함)는 "data"입니다. 스펙트럼은 봉우리 위치만 점으로 적습니다.
- 실제 측정점만 읽습니다. 맞춤선(fit)과 눈안내선은 점으로 만들지 말고 trend에 적습니다.
- 축 눈금을 기준으로 읽고, 로그축이면 실제 값으로 변환합니다. 축이 두 개(좌/우)면 패널을 "a-left", "a-right"로 나눕니다.
- 범례나 캡션에 offset이 있으면 y_offset에 적고, points는 그림에 보이는 값 그대로 둡니다. 둘이 다르면 범례를 따르고 unreadable에 차이를 적습니다.
- 항목형(막대) x축은 x에 0, 1, 2 ... 를 쓰고 항목 이름은 series의 condition에 순서대로 적습니다.
- trend에는 보이는 것만 씁니다. 원인을 추측하지 않습니다.
- 읽을 수 없으면 series를 []로 두고 unreadable에 이유를 씁니다. 추측으로 점을 만들지 마세요."""


def _norm(s: str) -> str:
    return "".join(ch for ch in s.lower() if ch.isalnum())


def extract_once(fig: FigureCrop, vlm: LLM, temperature: float) -> dict | None:
    try:
        raw = vlm.chat(image_message(PROMPT.format(caption=fig.caption), fig.png),
                       temperature=temperature, max_tokens=4096)
        d = parse_json(raw)
        return d if isinstance(d, dict) else None
    except Exception:
        return None


def ensemble(samples: list[dict], label: str, page: int, caption: str,
             rel_tol: float = 0.05, spread_flag: float = 0.10) -> FigureData:
    fd = FigureData(label=label, page=page, caption=caption, n_samples=len(samples))
    if not samples:
        fd.flags.append("no_valid_samples")
        return fd
    ref = samples[0]
    fd.x_label, fd.x_unit = ref.get("x_label", ""), ref.get("x_unit", "")
    fd.y_label, fd.y_unit = ref.get("y_label", ""), ref.get("y_unit", "")
    # 시리즈 이름으로 정렬
    by_series: dict[str, list[list[tuple[float, float]]]] = defaultdict(list)
    names: dict[str, str] = {}
    meta: dict[str, dict] = {}
    for s in samples:
        for ser in s.get("series", []):
            key = _norm(str(ser.get("name", "")))
            names.setdefault(key, str(ser.get("name", "")))
            pts = []
            for p in ser.get("points", []):
                try:
                    pts.append((float(p[0]), float(p[1])))
                except (TypeError, ValueError, IndexError):
                    continue
            by_series[key].append(pts)
            meta.setdefault(key, ser)
    for key, runs in by_series.items():
        if not any(runs):
            continue
        base = max(runs, key=len)                # 가장 점이 많은 실행을 기준 x로
        xs = [p[0] for p in base]
        span = (max(xs) - min(xs)) if len(xs) > 1 else (abs(xs[0]) or 1.0)
        tol = max(span * rel_tol, 1e-12)
        merged = []
        for bx, by in base:
            ys = [by]
            for run in runs:
                if run is base:
                    continue
                near = min(run, key=lambda p: abs(p[0] - bx), default=None)
                if near and abs(near[0] - bx) <= tol:
                    ys.append(near[1])
            med = statistics.median(ys)
            spread = (max(ys) - min(ys)) / abs(med) if med else (max(ys) - min(ys))
            merged.append(FigurePoint(x=bx, y=med, spread=round(spread, 4), n=len(ys)))
        fd.series.append(FigureSeries(
            name=names[key], points=merged, condition=str(meta[key].get("condition") or ""),
            marker=str(meta[key].get("marker") or ""), y_offset=_num(meta[key].get("y_offset"))))
        if any(p.n < len(samples) for p in merged):
            fd.flags.append(f"point_not_in_all_runs:{names[key]}")
        if len(runs) < len(samples):
            fd.flags.append(f"series_missing_in_some_runs:{names[key]}")
    if any(p.spread > spread_flag for s in fd.series for p in s.points):
        fd.flags.append("high_variance")
    return fd


def _num(v, default: float = 0.0) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _panels(sample: dict) -> dict[str, dict]:
    """응답을 {패널: 내용}으로. 패널 구분 없이 series만 준 응답도 받는다."""
    ps = sample.get("panels")
    if not isinstance(ps, list):
        ps = [sample] if "series" in sample else []
    return {str(p.get("panel") or "").strip("() ").lower(): p for p in ps if isinstance(p, dict)}


def _fill_meta(fd: FigureData, p: dict) -> None:
    fd.chart_type = str(p.get("chart_type") or "")
    fd.trend = str(p.get("trend") or "")
    fd.unreadable = [str(u) for u in p.get("unreadable") or []]
    for ax in ("x", "y"):
        if p.get(f"{ax}_scale") in ("linear", "log", "category"):
            setattr(fd, f"{ax}_scale", p[f"{ax}_scale"])
        r = p.get(f"{ax}_range")
        if isinstance(r, list) and len(r) == 2 and all(isinstance(v, (int, float)) for v in r):
            setattr(fd, f"{ax}_range", [float(min(r)), float(max(r))])


def check_axes(fd: FigureData, slack: float = 0.03) -> None:
    """축 범위 밖의 점은 축을 잘못 읽었다는 신호다."""
    for ax in ("x", "y"):
        r = getattr(fd, f"{ax}_range")
        if len(r) != 2 or getattr(fd, f"{ax}_scale") == "category":
            continue
        pad = (r[1] - r[0]) * slack
        if any(not r[0] - pad <= getattr(p, ax) <= r[1] + pad for s in fd.series for p in s.points):
            fd.flags.append(f"outside_{ax}_axis")


def extract_figures(figs: list[FigureCrop], vlm: LLM, n_samples: int = 3) -> list[FigureData]:
    out = []
    for f in figs:
        runs = []
        for i in range(n_samples):
            d = extract_once(f, vlm, temperature=0.0 if i == 0 else 0.3)
            if d:
                runs.append(_panels(d))
        names = list(dict.fromkeys(k for r in runs for k in r)) or [""]
        for name in names:
            got = [r[name] for r in runs if name in r]
            kinds = [p.get("kind") for p in got if p.get("kind") in ("data", "image", "schematic")]
            kind = statistics.mode(kinds) if kinds else ("data" if got else "unknown")
            fd = ensemble([p for p in got if p.get("series")] if kind == "data" else [], f.label, f.page, f.caption)
            fd.panel, fd.kind, fd.n_samples, fd.reading_method = name, kind, n_samples, "vlm"
            if kind in ("image", "schematic"):
                fd.flags = []                              # 사진은 수치화 대상이 아니므로 오류가 아니다
            if got:
                _fill_meta(fd, got[0])
            if len(got) < len(runs):
                fd.flags.append("panel_missing_in_some_runs")
            if fd.unreadable and kind == "data":
                fd.flags.append("has_unreadable")
            check_axes(fd)
            out.append(fd)
    return out
