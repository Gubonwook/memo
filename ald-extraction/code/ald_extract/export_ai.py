"""같은 PaperRecord에서 두 가지를 만든다.
  notes/ + chunks.jsonl : 듀얼 브레인용 (사람이 읽는 마크다운, 검색 조각)
  *.train/val/test.jsonl : LLM·판정 모델 학습용
redact=True면 원문 문장을 빼고 요약과 위치만 남긴다 (공개 저장소용)."""
import json
import re
from pathlib import Path

from .schema import FigureData, Measurement, PaperRecord, Process

OK_FLAGS = {"v:figure_agrees"}


def _slug(s: str) -> str:
    return re.sub(r"[^0-9A-Za-z가-힣._-]+", "-", s).strip("-")


def _fslug(f: FigureData) -> str:
    return _slug(re.sub(r"[.\s]", "", f.ref))              # "Fig. 3b" → "Fig3b"


def _g(v) -> str:
    return "" if v is None else f"{v:g}"


def _y(s: str) -> str:
    return json.dumps(s, ensure_ascii=False)


def precursors(r: PaperRecord) -> list[str]:
    return list(dict.fromkeys(x.name for p in r.processes for x in p.precursors))


def condition(p: Process) -> str:
    pre = " + ".join(x.name for x in p.precursors) or "전구체 미기재"
    co = " + ".join(x.name for x in p.coreactants)
    out = [f"{p.material or '막 미기재'}: {pre}" + (f" / {co}" if co else ""), f"기판 {p.substrate or '미기재'}"]
    if p.surface_treatment:
        out.append(f"처리 {p.surface_treatment}")
    if p.deposition_temp_c is not None:
        out.append(f"{p.deposition_temp_c:g} °C")
    if p.cycles is not None:
        out.append(f"{p.cycles} cycles")
    if p.supercycle:
        out.append(p.supercycle)
    return ", ".join(out)


def meas_text(m: Measurement) -> str:
    src = m.source.ref or (f"p.{m.source.page}" if m.source.page else "위치 미기재")
    c = f" ({m.condition})" if m.condition else ""
    return f"{m.name} = {_g(m.value)} {m.unit}{c} [{src}]"


def fig_text(f: FigureData, redact: bool = False, with_links: bool = True) -> str:
    """그림 하나를 글로. 검색과 LLM 입력에 그대로 쓴다."""
    o = [f"{f.ref} ({f.chart_type or f.kind}). x: {f.x_label} [{f.x_unit}], y: {f.y_label} [{f.y_unit}]."]
    if f.caption and not redact:
        o.append(f"캡션: {f.caption}")
    for s in f.series:
        pts = "; ".join(f"({p.x:g}, {p.y - s.y_offset:.4g})" for p in s.points)
        off = f" (그림에서 {s.y_offset:g} 띄운 값을 뺀 결과)" if s.y_offset else ""
        o.append(f"- {s.name}{', ' + s.condition if s.condition else ''}{off}: {pts}")
    if f.trend:
        o.append(f"경향: {f.trend}")
    for d in f.derived:
        o.append(f"계산값(논문 주장 아님) {d.series}: {d.name} = {d.value:g} {d.unit} ({d.method})")
    for l in f.links if with_links else []:
        body = l.summary if redact or not l.sentence else l.sentence
        if body:
            o.append(f"본문 {l.location or 'p.' + str(l.page)}: {body}")
        for c in l.checks:
            o.append(f"  · 본문 {c.value:g} {c.unit} ↔ 그림 {_g(c.figure_value)} ({c.where}): {'일치' if c.status == 'agrees' else '확인 필요'}")
    if f.unreadable:
        o.append("주의: " + "; ".join(f.unreadable))
    return "\n".join(o)


def to_notes(records: list[PaperRecord], out: Path, redact: bool = False) -> int:
    out = Path(out)
    (out / "papers").mkdir(parents=True, exist_ok=True)
    (out / "figures").mkdir(exist_ok=True)
    idx, n = ["# 목차", "", "노트마다 한 줄. 먼저 이 파일을 읽고 필요한 노트만 연다.", "", "## 논문", ""], 0
    figs = []
    for r in records:
        slug = _slug(r.paper_id)
        films = list(dict.fromkeys(p.material for p in r.processes if p.material))
        subs = list(dict.fromkeys(p.substrate for p in r.processes if p.substrate))
        desc = f"{', '.join(films) or 'ALD'} — 전구체 {', '.join(precursors(r)) or '미기재'}; 기판 {', '.join(subs[:6])}"
        al = list(dict.fromkeys(precursors(r) + [x.smiles for p in r.processes for x in p.precursors if x.smiles]))
        L = ["---", f"title: {_y(r.title)}", f"description: {_y(desc)}", f"aliases: {json.dumps(al, ensure_ascii=False)}",
             f"tags: {json.dumps(['ALD'] + films, ensure_ascii=False)}", f"doi: {_y(r.doi)}", f"url: {_y(r.url)}",
             f"license: {_y(r.license)}", f"review_status: {r.review_status}", "type: paper", "---", "", f"# {r.title}", "", "## 공정과 결과", ""]
        for p in r.processes:
            L.append(f"- **{p.label}** {condition(p)}" + (f" → 성장: {p.growth_outcome}" if p.growth_outcome else "")
                     + (f" → 흡착: {p.adsorption_outcome}" if p.adsorption_outcome else ""))
            L += [f"  - {meas_text(m)}" for m in p.measurements]
            if p.notes:
                L.append(f"  - 메모: {p.notes}")
        dfigs = [f for f in r.figures if f.kind == "data"]
        if dfigs:
            L += ["", "## 그림", ""] + [f"- [[{slug}-{_fslug(f)}]] {f.y_label} vs {f.x_label}" for f in dfigs]
        if r.issues:
            L += ["", "## 확인 필요", ""] + [f"- {i}" for i in r.issues]
        (out / "papers" / f"{slug}.md").write_text("\n".join(L) + "\n", encoding="utf-8"); n += 1
        idx.append(f"- [[{slug}]] {desc}")
        for f in dfigs:
            fs = f"{slug}-{_fslug(f)}"
            fd = f"{f.y_label} vs {f.x_label} ({', '.join(s.name for s in f.series)}) — {r.title}"
            M = ["---", f"title: {_y(f.ref + ' · ' + r.title)}", f"description: {_y(fd)}", f"tags: {json.dumps(['ALD', 'figure'] + films, ensure_ascii=False)}",
                 f"paper: \"[[{slug}]]\"", f"review_status: {r.review_status}", f"flags: {json.dumps(f.flags, ensure_ascii=False)}", "type: figure", "---", "",
                 fig_text(f, redact), "", f"논문: [[{slug}]]"]
            (out / "figures" / f"{fs}.md").write_text("\n".join(M) + "\n", encoding="utf-8"); n += 1
            figs.append(f"- [[{fs}]] {fd}")
    (out / "index.md").write_text("\n".join(idx + (["", "## 그림", ""] + figs if figs else [])) + "\n", encoding="utf-8")
    return n


def to_chunks(records: list[PaperRecord], path: Path, redact: bool = False) -> int:
    """검색 조각. 조각 하나만 읽어도 어느 논문의 무슨 조건인지 알 수 있게 머리말을 붙인다."""
    rows = []
    for r in records:
        head = f"[{r.title} | {r.doi or r.url}]"
        base = {"paper_id": r.paper_id, "doi": r.doi, "url": r.url, "license": r.license, "review_status": r.review_status, "precursors": precursors(r)}
        for p in r.processes:
            t = [head, condition(p)]
            if p.growth_outcome:
                t.append(f"성장 결과: {p.growth_outcome}")
            if p.adsorption_outcome:
                t.append(f"흡착 결과: {p.adsorption_outcome}")
            t += [meas_text(m) for m in p.measurements]
            if not redact:
                t += [f"근거: {q}" for q in dict.fromkeys(m.source.quote for m in p.measurements if m.source.quote)]
            if p.notes:
                t.append(f"메모: {p.notes}")
            rows.append({"id": f"{r.paper_id}#{p.label}", "type": "process", "text": "\n".join(t), **base})
        for f in r.figures:
            if f.kind == "data" and f.series:
                rows.append({"id": f"{r.paper_id}#{_fslug(f)}", "type": "figure", "text": head + "\n" + fig_text(f, redact), "flags": f.flags, **base})
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    _dump(rows, Path(path))
    return len(rows)


def _dump(rows: list[dict], path: Path) -> None:
    path.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in rows), encoding="utf-8")


def split_groups(records: list[PaperRecord]) -> dict[str, str]:
    """전구체를 하나라도 공유하는 논문은 한 묶음. 묶음째로 나눠야 '처음 보는 전구체' 성능을 잰다."""
    parent: dict[str, str] = {}

    def find(a: str) -> str:
        parent.setdefault(a, a)
        while parent[a] != a:
            a = parent[a]
        return a
    for r in records:
        for c in precursors(r):
            a, b = find("paper:" + r.paper_id), find("pre:" + re.sub(r"[\s\-_()]+", "", c).lower())
            if a != b:
                parent[max(a, b)] = min(a, b)
        find("paper:" + r.paper_id)
    return {r.paper_id: find("paper:" + r.paper_id) for r in records}


def assign_splits(records: list[PaperRecord], val: float = 0.1, test: float = 0.1) -> dict[str, str]:
    groups = split_groups(records)
    order = sorted(set(groups.values()))
    # 묶음이 적으면 비율을 맞출 수 없다. 이때는 전부 train으로 두고 LOPO로 평가한다
    if len(order) < 10:
        return {k: "train" for k in groups}
    nt, nv = max(1, round(len(order) * test)), max(1, round(len(order) * val))
    import random
    random.Random(0).shuffle(order)
    lab = {g: "test" if i < nt else "val" if i < nt + nv else "train" for i, g in enumerate(order)}
    return {k: lab[g] for k, g in groups.items()}


def usable(m: Measurement) -> bool:
    return m.value is not None and m.confidence >= 0.7 and not [f for f in m.flags if f.startswith("v:") and f not in OK_FLAGS]


def decision_prompt(row: dict) -> str:
    """판정 문제를 LLM에 묻는 글로. 학습과 평가가 반드시 같은 글을 쓰게 한 곳에 둔다."""
    s, o = row["state"], []
    for k, name in (("precursors", "전구체"), ("coreactants", "반응물")):
        o.append(f"{name}: " + ("; ".join(x["name"] + (f" | SMILES {x['smiles']}" if x.get("smiles") else "")
                 + (" | 플라즈마" if x.get("plasma") else "") + (f" | {x['pulse_s']:g} s" if x.get("pulse_s") else "") for x in s[k]) or "정보 없음"))
    for k, name, unit in (("material", "막", ""), ("substrate", "기판", ""), ("surface_treatment", "표면 처리", ""), ("temp_c", "온도", " °C"),
                          ("cycles", "사이클", ""), ("sequence", "순서", "")):
        o.append(f"{name}: " + (f"{s[k]}{unit}" if s.get(k) not in (None, "") else "정보 없음"))
    return "\n".join(o) + f"\n\n질문: {row['question']}\n보기: {' / '.join(row['options'])}\n보기 중 하나만 그대로 출력하세요."


def to_train(records: list[PaperRecord], out: Path, allow_unverified: bool = False, redact: bool = False) -> dict[str, int]:
    """human_verified만 쓴다. 형식 확인용으로만 allow_unverified=True."""
    recs = [r for r in records if allow_unverified or r.review_status == "human_verified"]
    split, groups = assign_splits(recs), split_groups(recs)
    chat: dict[str, list] = {"train": [], "val": [], "test": []}
    dec: dict[str, list] = {"train": [], "val": [], "test": []}
    for r in recs:
        sp = split[r.paper_id]
        meta = {"paper_id": r.paper_id, "doi": r.doi, "license": r.license, "review_status": r.review_status, "group": groups[r.paper_id]}

        def add(task: str, user: str, answer: str, **kw) -> None:
            chat[sp].append({"messages": [{"role": "user", "content": user}, {"role": "assistant", "content": answer}], "meta": {"task": task, **meta, **kw}})
        for p in r.processes:
            for m in p.measurements:
                if usable(m) and m.source.quote and not redact:
                    add("extract", f"다음 문장에서 {m.name} 값을 JSON으로 추출하세요. 없으면 null.\n\n{m.source.quote}",
                        json.dumps({"name": m.name, "value": m.value, "unit": m.unit, "condition": m.condition}, ensure_ascii=False), process=p.label)
            state = {"material": p.material, "precursors": [{"name": x.name, "smiles": x.smiles, "pulse_s": x.pulse_s} for x in p.precursors],
                     "coreactants": [{"name": x.name, "smiles": x.smiles, "plasma": x.plasma, "pulse_s": x.pulse_s} for x in p.coreactants],
                     "substrate": p.substrate, "surface_treatment": p.surface_treatment, "temp_c": p.deposition_temp_c, "cycles": p.cycles, "sequence": p.supercycle}
            pre = "+".join(x.name for x in p.precursors)
            for q, opts, lab in (("이 조건에서 막이 성장하는가?", ["growth", "delayed", "partial", "none"], p.growth_outcome),
                                 ("전구체가 이 표면에 흡착하는가?", ["yes", "partial", "no"], p.adsorption_outcome)):
                if lab:
                    dec[sp].append({"state": state, "question": q, "type": "choice", "options": opts, "label": lab, "group": pre, "meta": {**meta, "process": p.label}})
        for f in r.figures:
            bad = {"high_variance", "outside_x_axis", "outside_y_axis", "no_valid_samples"} & set(f.flags)
            if f.kind != "data" or not f.series or bad:
                continue
            ctx = fig_text(f, redact, with_links=False)        # 대조 결과가 들어가면 정답이 샌다
            for s in f.series:
                for pt in s.points:
                    add("figure_value", f"{ctx}\n\n질문: {f.ref}에서 {s.name} 계열의 {f.x_label}={pt.x:g}일 때 {f.y_label}은(는)?",
                        f"약 {pt.y - s.y_offset:.3g} {f.y_unit}입니다. 근거: {f.ref}의 그래프에서 읽은 근삿값.", figure=f.ref)
            for l in f.links:
                for c in l.checks:
                    if c.status != "agrees":
                        continue
                    # 맞는 예만 있으면 항상 "맞다"고 답하게 되므로, 값을 바꾼 틀린 예를 하나씩 만든다
                    for v, ok in ((c.value, True), (round(c.value * 1.5, 4), False)):
                        add("text_figure_match", f"{ctx}\n\n질문: {c.where} 값이 {v:g} {c.unit}라는 설명은 이 그림과 맞습니까?",
                            f"{'맞습니다' if ok else '맞지 않습니다'}. 그림에서는 약 {_g(c.figure_value)} {c.unit}입니다.", figure=f.ref, synthetic=not ok)
    for sp, rows in dec.items():                               # 같은 조건의 중복은 하나로, 라벨이 서로 다르면 모두 뺀다
        by: dict[str, list] = {}
        for x in rows:
            by.setdefault(json.dumps([x["state"], x["question"]], ensure_ascii=False), []).append(x)
        dec[sp] = [v[0] for v in by.values() if len({x["label"] for x in v}) == 1]
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    n = {}
    dchat = {sp: [{"messages": [{"role": "user", "content": decision_prompt(x)}, {"role": "assistant", "content": x["label"]}],
                   "meta": {"task": "decision", **x["meta"], "precursor": x["group"]}} for x in rows] for sp, rows in dec.items()}
    for name, d in (("chat", chat), ("decision", dec), ("decision_chat", dchat)):
        for sp, rows in d.items():
            _dump(rows, out / f"{name}.{sp}.jsonl"); n[f"{name}.{sp}"] = len(rows)
    return n
