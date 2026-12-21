import json

import pytest
from PIL import Image, ImageDraw

from ald_extract.digitize import Axis, digitize
from ald_extract.export_ai import split_groups, to_chunks, to_notes, to_train
from ald_extract.figures import extract_figures
from ald_extract.link import check_values, derive_fits, link_figures, refs_in, sentences, values_in
from ald_extract.llm import FakeLLM
from ald_extract.parse import CAPTION_RE, FigureCrop, ParsedPaper
from ald_extract.schema import (FigureData, FigurePoint, FigureSeries, Measurement, PaperRecord, Precursor, Process, Source)


def fig(offset=0.0):
    pts = [FigurePoint(x=x, y=0.1 * x - 1 + offset) for x in (50, 100, 150, 200)]
    return FigureData(label="Fig. 1", panel="b", kind="data", x_label="ALD cycles", x_unit="cycle", y_label="Thickness", y_unit="nm",
                      series=[FigureSeries(name="TiN", y_offset=offset, points=pts)])


def test_refs():
    assert refs_in("see Fig. 1b") == {("1", "b")}
    assert refs_in("Figure 1(b) and Figs. 2a,c and 3") == {("1", "b"), ("2", "a"), ("2", "c"), ("3", "")}
    assert refs_in("Fig. 2a–c") == {("2", "a"), ("2", "b"), ("2", "c")}
    assert refs_in("Fig. S3a") == {("S3", "a")}
    assert refs_in("Figure 1 a linear trend") <= {("1", ""), ("1", "a")}   # 띄어쓴 a는 모호하다
    assert refs_in("Figure 3 shows a drop") == {("3", "")}


def test_sentences_keep_abbreviations():
    s = sentences("The GPC is shown in Fig. 1b. It was 1.0 Å/cycle vs. 0.9 before. Next.")
    assert len(s) == 3 and s[0].endswith("Fig. 1b.")


def test_values_list_and_temperature_ignored():
    v = values_in("GPCs of 0.5, 1.2, and 1.6 Å/cycle at 180 °C")
    assert [x[0] for x in v] == [0.5, 1.2, 1.6]


def test_fit_removes_offset_and_checks_units():
    f = fig(offset=10)
    derive_fits(f)
    d = {x.name: x.value for x in f.derived}
    assert d["growth_per_cycle"] == pytest.approx(0.1) and d["x_intercept"] == pytest.approx(10) and d["y_intercept"] == pytest.approx(-1)
    c = check_values(f, "The GPC was 1.0 Å/cycle.")[0]          # nm/cycle 그림값과 Å/cycle 본문 비교
    assert c.status == "agrees" and c.figure_value == pytest.approx(1.0)
    assert check_values(f, "The GPC was 1.6 Å/cycle.")[0].status == "check"
    assert check_values(f, "The resistivity was 13 %.") == []    # 비교할 축이 없으면 판단하지 않음


def test_link_attaches_sentences_to_panel():
    paper = ParsedPaper("x", pages=["Films were grown. Fig. 1b shows a GPC of 1.0 Å/cycle on TiN. It is linear. Fig. 1a shows XRD.\nFig. 1. Caption text."])
    rec = PaperRecord(paper_id="x", figures=[fig()])
    link_figures(rec, paper); link_figures(rec, paper)          # 두 번 돌려도 중복되지 않음
    l = rec.figures[0].links
    assert len(l) == 1 and l[0].before == "Films were grown." and l[0].after == "It is linear."
    assert l[0].checks[0].status == "agrees" and "text_value_check" not in rec.figures[0].flags


def test_panels_images_and_axis_check():
    out = {"panels": [
        {"panel": "a", "kind": "image", "series": []},
        {"panel": "b", "kind": "data", "x_label": "T", "x_unit": "C", "x_range": [100, 300], "y_label": "GPC", "y_unit": "nm/cycle", "y_range": [0, 1],
         "series": [{"name": "s", "y_offset": 0, "points": [[150, 0.5], [250, 5.0]]}]}]}
    fds = extract_figures([FigureCrop(1, "Fig. 2", "cap", b"")], FakeLLM(lambda m: json.dumps(out)), 2)
    assert [f.panel for f in fds] == ["a", "b"] and fds[0].kind == "image" and fds[0].flags == []
    assert "outside_y_axis" in fds[1].flags


def test_digitize_synthetic():
    im = Image.new("RGB", (400, 300), "white"); d = ImageDraw.Draw(im)
    X, Y = Axis(50, 0, 350, 200), Axis(250, 0, 50, 20)
    truth = [(50, 5.0), (100, 9.5), (150, 14.0), (200, 19.0)]
    for x, y in truth:
        px, py = 50 + x * 1.5, 250 - y * 10
        d.ellipse([px - 5, py - 5, px + 5, py + 5], fill=(31, 119, 180))
    d.line([(50, 250), (350, 60)], fill="pink", width=2)
    d.ellipse([60, 20, 70, 30], fill=(31, 119, 180))              # 범례 기호
    pts = digitize(im, X, Y, (31, 119, 180), exclude=[(55, 10, 120, 40)])
    assert len(pts) == 4
    for p, (x, y) in zip(pts, truth):
        assert p.x == pytest.approx(x, abs=1) and p.y == pytest.approx(y, abs=0.1)


def rec(pid, pre, status="human_verified", outcome="growth"):
    return PaperRecord(paper_id=pid, title=pid, license="CC BY 4.0", review_status=status, processes=[Process(
        material="HfO2", substrate="SiO2", precursors=[Precursor(name=p) for p in pre], growth_outcome=outcome,
        measurements=[Measurement(name="growth_per_cycle", value=1.0, unit="Å/cycle", source=Source(quote="SECRET QUOTE 1.0 Å/cycle"))])])


def test_train_needs_human_review_and_groups_precursors(tmp_path):
    assert sum(to_train([rec("a", ["TMA"], "ai_checked")], tmp_path).values()) == 0
    g = split_groups([rec("a", ["TMA"]), rec("b", ["TMA", "TDMAHf"]), rec("c", ["TDMA Hf"]), rec("d", ["TiCl4"])])
    assert g["a"] == g["b"] == g["c"] != g["d"]
    n = to_train([rec(f"p{i}", [f"L{i // 2}"]) for i in range(40)], tmp_path)
    sp = {}
    for s in ("train", "val", "test"):
        sp[s] = {json.loads(l)["group"] for l in (tmp_path / f"decision.{s}.jsonl").read_text(encoding="utf-8").splitlines()}
    assert all(sp.values()) and not (sp["train"] & sp["test"]) and not (sp["train"] & sp["val"]) and n["decision.train"] == 16


def test_redact_removes_quotes(tmp_path):
    rs = [rec("a", ["TMA"])]
    to_notes(rs, tmp_path / "n", redact=True); to_chunks(rs, tmp_path / "c.jsonl", redact=True); to_train(rs, tmp_path / "t", redact=True)
    assert not any("SECRET" in p.read_text(encoding="utf-8") for p in tmp_path.rglob("*") if p.is_file())
    to_chunks(rs, tmp_path / "c.jsonl")
    assert "SECRET" in (tmp_path / "c.jsonl").read_text(encoding="utf-8")


def test_caption_vs_body_sentence():
    assert CAPTION_RE.match("Fig. 1. GPC vs temperature") and CAPTION_RE.match("Figure 2 (a) GPC") and CAPTION_RE.match("Figure 3: X")
    assert not CAPTION_RE.match("Fig. 1b shows a GPC") and not CAPTION_RE.match("Figure 2 (a) shows")


def test_training_context_has_no_answer_and_has_negatives(tmp_path):
    r = rec("a", ["TMA"]); f = fig(); f.links = []; r.figures = [f]
    link_figures(r, ParsedPaper("a", pages=["Fig. 1b gives a GPC of 1.0 Å/cycle."]))
    to_train([r], tmp_path)
    rows = [json.loads(l) for l in (tmp_path / "chat.train.jsonl").read_text(encoding="utf-8").splitlines()]
    m = [x for x in rows if x["meta"]["task"] == "text_figure_match"]
    assert len(m) == 2 and {x["meta"]["synthetic"] for x in m} == {True, False}
    assert not any("일치" in x["messages"][0]["content"] for x in m)


def test_conflicting_labels_dropped(tmp_path):
    n = to_train([rec("a", ["TMA"]), rec("b", ["TMA"], outcome="none"), rec("c", ["X"]), rec("d", ["X"])], tmp_path)
    assert n["decision.train"] == 1


def test_extra_body_reaches_request(monkeypatch):
    import io

    from ald_extract import llm as L
    from ald_extract.config import Config
    monkeypatch.setenv("ALD_LLM_BASE_URL", "http://x/v1"); monkeypatch.setenv("ALD_LLM_MODEL", "m")
    monkeypatch.setenv("ALD_LLM_EXTRA", '{"chat_template_kwargs": {"enable_thinking": false}}')
    sent = {}

    def fake(req, timeout):
        sent.update(json.loads(req.data))
        return io.BytesIO(b'{"choices":[{"message":{"content":"ok"}}]}')
    monkeypatch.setattr(L.urllib.request, "urlopen", fake)
    assert L.OpenAICompatLLM(Config.from_env().llm).chat([]) == "ok"
    assert sent["chat_template_kwargs"] == {"enable_thinking": False}


def test_decision_eval_and_chat_use_same_prompt(tmp_path):
    from ald_extract.evaluate import evaluate_decisions
    to_train([rec("a", ["TMA"]), rec("b", ["X"], outcome="none")], tmp_path)
    rows = [json.loads(l) for l in (tmp_path / "decision.train.jsonl").read_text(encoding="utf-8").splitlines()]
    chat = [json.loads(l) for l in (tmp_path / "decision_chat.train.jsonl").read_text(encoding="utf-8").splitlines()]
    llm = FakeLLM(lambda m: "growth")
    r = next(iter(evaluate_decisions(rows, llm).values()))
    assert r["accuracy"] == 0.5 and r["balanced_accuracy"] == 0.5 == r["majority"]
    assert [c[0][0]["content"] for c in llm.calls] == [c["messages"][0]["content"] for c in chat]
    assert "growth" not in chat[0]["messages"][0]["content"].split("보기:")[0]      # 정답이 새지 않음
    assert next(iter(evaluate_decisions(rows, FakeLLM(lambda m: "모르겠음")).values()))["invalid"] == 2
