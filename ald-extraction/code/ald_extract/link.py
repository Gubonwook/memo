"""그림과 본문 연결. LLM 없이 규칙으로만 동작한다.
(1) 'Fig. 3b'를 언급한 문장을 찾아 그 패널에 붙인다.
(2) 두께-사이클 그래프는 직선 맞춤으로 GPC와 절편을 계산한다 (derived, 논문 주장 아님).
(3) 그 문장의 숫자를 그림 값·계산값과 대조한다. 맞지 않아도 '틀림'이 아니라 'check'로만 남긴다."""
import re

import numpy as np

from .parse import CAPTION_RE, ParsedPaper
from .schema import DerivedValue, FigureData, PaperRecord, TextLink, ValueCheck

_ONE = r"S?\d+(?:\s?\(?[a-h]\)?(?![A-Za-z])(?:\s?[,–-]\s?\(?[a-h]\)?(?![A-Za-z]))*)?"
REF_RE = re.compile(rf"\bFig(?:ure)?s?\.?\s*({_ONE}(?:\s*(?:,|and|&)\s*{_ONE})*)", re.I)
_ABBR = re.compile(r"\b(Figs?|Eqs?|Refs?|Sec|Tab|et al|e\.g|i\.e|vs|approx|ca|cf|No|Dr|St)\.", re.I)
_NUM = r"[-+]?\d+(?:\.\d+)?"


def refs_in(text: str) -> set[tuple[str, str]]:
    """'Figs. 1a,b and 3' → {('1','a'), ('1','b'), ('3','')}"""
    out: set[tuple[str, str]] = set()
    for m in REF_RE.finditer(text):
        for part in re.finditer(r"(S?\d+)((?:\s?[,–-]?\s?\(?[a-h]\)?(?![A-Za-z]))*)", m.group(1), re.I):
            num, tail = part.group(1).upper(), part.group(2).lower()
            letters = re.findall(r"[a-h]", tail)
            for r in re.finditer(r"([a-h])\)?\s?[–-]\s?\(?([a-h])", tail):
                letters += [chr(c) for c in range(ord(r.group(1)), ord(r.group(2)) + 1)]
            out |= {(num, l) for l in letters} or {(num, "")}
    return out


def sentences(page_text: str) -> list[str]:
    t = re.sub(r"(\w)-\n(\w)", r"\1\2", page_text)            # 줄 끝 하이픈
    t = re.sub(r"\s+", " ", t)
    t = _ABBR.sub(lambda m: m.group(0).replace(".", "\u0001"), t)
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z(\[가-힣])", t)
    return [p.replace("\u0001", ".").strip() for p in parts if p.strip()]


def _unit(u: str) -> str:
    u = u.lower().replace("å", "a").replace("å", "a").replace("ångström", "a").replace("−", "-")
    u = re.sub(r"\bper\b|\s*/\s*", "/", u)
    u = re.sub(r"\s*cycle-1|\s*cycle\^-1", "/cycle", u)
    u = re.sub(r"cycles?", "cycle", u).replace("°", "").replace(" ", "")
    return u


_TO_NM = {"a": ("nm", .1), "nm": ("nm", 1.0), "a/cycle": ("nm/cycle", .1), "nm/cycle": ("nm/cycle", 1.0)}


def _canon(v: float, unit: str) -> tuple[float, str]:
    u = _unit(unit)
    if u in _TO_NM:
        c, k = _TO_NM[u]
        return v * k, c
    return v, u


UNIT_RE = r"(?:Å|Å|A|nm)\s*(?:/|per|\s)\s*cycle(?:s)?(?:\s?[-−^]\s?1)?|(?:Å|Å|nm)\b|°\s?C\b|%"
VALUE_RE = re.compile(rf"((?:{_NUM}(?:\s*(?:,|and|to|–|or)\s*(?:and\s+)?)+)*{_NUM})\s*({UNIT_RE})")


def values_in(sentence: str) -> list[tuple[float, str]]:
    """'0.5, 1.2, and 1.6 Å/cycle' → 세 값 모두. 온도는 조건이므로 뺀다."""
    out = []
    for m in VALUE_RE.finditer(sentence.replace("−", "-")):
        if "C" in m.group(2) and "°" in m.group(2):
            continue
        out += [(float(n), m.group(2)) for n in re.findall(_NUM, m.group(1))]
    return out


def derive_fits(fd: FigureData) -> None:
    """x가 사이클 수, y가 두께일 때만. 기울기 = GPC, y절편과 x절편(지연의 추정치)도 남긴다."""
    fd.derived = []
    fd.flags = [f for f in fd.flags if not f.startswith("fit_")]
    if "cycle" not in (fd.x_label + fd.x_unit).lower() or _unit(fd.y_unit) not in ("nm", "a"):
        return
    for s in fd.series:
        if len(s.points) < 3:
            fd.flags.append(f"fit_skipped_few_points:{s.name}")
            continue
        x = np.array([p.x for p in s.points]); y = np.array([p.y - s.y_offset for p in s.points])
        if np.ptp(x) == 0:
            continue
        k, b = np.polyfit(x, y, 1)
        ss = float(((y - y.mean()) ** 2).sum())
        r2 = 1 - float(((y - k * x - b) ** 2).sum()) / ss if ss else 0.0
        how = f"linear fit, n={len(x)}, R2={r2:.4f}" + (f", y_offset {s.y_offset:g} 제거" if s.y_offset else "")
        fd.derived.append(DerivedValue(name="growth_per_cycle", value=round(float(k), 5), unit=f"{fd.y_unit}/cycle", series=s.name, method=how))
        fd.derived.append(DerivedValue(name="y_intercept", value=round(float(b), 4), unit=fd.y_unit, series=s.name, method=how))
        if k > 0:
            fd.derived.append(DerivedValue(name="x_intercept", value=round(float(-b / k), 1), unit="cycle", series=s.name, method=how))
        if r2 < 0.98:
            fd.flags.append(f"fit_not_linear:{s.name}")


def check_values(fd: FigureData, sentence: str, tol: float = 0.07) -> list[ValueCheck]:
    cand = []                                                  # (정규값, 정규단위, 위치)
    for s in fd.series:
        for p in s.points:
            v, u = _canon(p.y - s.y_offset, fd.y_unit)
            cand.append((v, u, f"series={s.name}, x={p.x:g}"))
    for d in fd.derived:
        v, u = _canon(d.value, d.unit)
        cand.append((v, u, f"fit:{d.series}"))
    out = []
    for val, unit in values_in(sentence):
        v, u = _canon(val, unit)
        same = [c for c in cand if c[1] == u]
        if not same:
            continue                                           # 비교할 축이 없으면 판단하지 않는다
        c = min(same, key=lambda c: abs(c[0] - v))
        ok = abs(c[0] - v) <= tol * max(abs(v), 1e-9)
        back = c[0] / (_TO_NM.get(_unit(unit), ("", 1.0))[1])
        out.append(ValueCheck(value=val, unit=unit, figure_value=round(back, 4), where=c[2], status="agrees" if ok else "check"))
    return out


def link_figures(rec: PaperRecord, paper: ParsedPaper) -> None:
    caps = {re.sub(r"\W+", "", f.caption)[:40].lower() for f in rec.figures if len(f.caption) > 15}
    index: dict[tuple[str, str], list[TextLink]] = {}
    for pno, text in enumerate(paper.pages, 1):
        ss = sentences(text)
        for i, s in enumerate(ss):
            if CAPTION_RE.match(s) or re.sub(r"\W+", "", s)[:40].lower() in caps:                            # 캡션 자신은 제외
                continue
            for r in refs_in(s):
                index.setdefault(r, []).append(TextLink(
                    page=pno, sentence=s, before=ss[i - 1] if i else "", after=ss[i + 1] if i + 1 < len(ss) else ""))
    for fd in rec.figures:
        m = re.search(r"S?\d+", fd.label, re.I)
        num, panel = (m.group(0).upper() if m else ""), fd.panel[:1]
        derive_fits(fd)
        hits = list(index.get((num, panel), []))
        if panel:
            hits += index.get((num, ""), [])                   # 'Fig. 3' 전체 언급도 각 패널에 붙인다
        else:
            hits += [l for (n, p), ls in index.items() if n == num and p for l in ls]
        uniq = {(l.page, l.sentence): l.model_copy(deep=True) for l in hits}
        fd.links = sorted(uniq.values(), key=lambda l: l.page or 0)
        fd.flags = [f for f in fd.flags if f not in ("no_text_link", "text_value_check")]
        for l in fd.links:
            l.checks = check_values(fd, l.sentence)
        if fd.kind == "data" and not fd.links:
            fd.flags.append("no_text_link")
        if any(c.status == "check" for l in fd.links for c in l.checks):
            fd.flags.append("text_value_check")
