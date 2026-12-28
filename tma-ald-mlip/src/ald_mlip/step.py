"""Sequential or batched TMA deposition, complete hydrolysis and thermal treatment."""

from __future__ import annotations

import argparse
import csv
import json
import math
from copy import copy
from pathlib import Path
from time import perf_counter

import numpy as np
from ase.io import read

from .dynamics import ramp
from .engine import dump, snapshot
from .exchange import check_exchange, exchange
from .film import deposited, network, summary
from .first_tma import relax_stage
from .hydrolysis import replace_all
from .incoming import Search
from .local import local_relax
from .pulses import Rules, balanced, inventory, validate
from .tma_water import audit


def parse(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=["first", "saturate", "compare", "water", "anneal"])
    p.add_argument("input", type=Path, help="One slab in ASE extended XYZ")
    p.add_argument("--out", type=Path, required=True)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--model")
    g.add_argument("--geometry-only", action="store_true")
    p.add_argument("--device", default="cpu")
    p.add_argument("--modal")
    p.add_argument("--region", choices=["crop", "full"], default="crop")
    p.add_argument("--radius", type=float, default=5.0)
    p.add_argument("--buffer", type=float, default=7.0)
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--trials", type=int, default=24)
    p.add_argument("--patience", type=int, default=3)
    p.add_argument(
        "--batch-size",
        type=int,
        help="TMA per relaxation, 1 sequential, 0 fill all separated sites",
    )
    p.add_argument(
        "--max-events",
        type=int,
        help="Abort limit, default scales with starting OH count",
    )
    p.add_argument("--steps", type=int, default=600)
    p.add_argument("--fmax", type=float, default=0.05)
    p.add_argument("--ramp-ps", type=float, default=1.0)
    p.add_argument("--hold-ps", type=float, default=1.0)
    p.add_argument("--dt-fs", type=float, default=0.25)
    cfg = p.parse_args(argv)
    if cfg.batch_size is None:
        cfg.batch_size = 0 if cfg.stage == "compare" else 1
    if cfg.stage == "compare" and cfg.batch_size == 1:
        p.error("Use a batch size >1 or 0 for comparison")
    if cfg.stage not in ("compare", "saturate") and cfg.batch_size != 1:
        p.error("Batching requires compare or saturate")
    for k, v in vars(cfg).items():
        if type(v) in (int, float) and (
            not math.isfinite(v)
            or v < 0
            or (v == 0 and k not in ("seed", "batch_size"))
        ):
            p.error(f"Invalid {k}")
    if cfg.radius < 3.5:
        p.error("Keep the whole DMA mobile with --radius >= 3.5 Å")
    if cfg.geometry_only and (cfg.modal or cfg.stage == "anneal"):
        p.error("Annealing and --modal require --model")
    for duration in (cfg.ramp_ps, cfg.hold_ps):
        steps = duration * 1000 / cfg.dt_fs
        if round(steps) < 1 or not math.isclose(steps, round(steps)):
            p.error("Choose durations that are positive integer multiples of --dt-fs")
    return cfg


def record(out, a, number, action, ch4, inv=None):
    row = {"event": number, "action": action, "CH4_out": ch4, **summary(a, inv)}
    path = out / "events.csv"
    with path.open("a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(row))
        if f.tell() == 0:
            w.writeheader()
        w.writerow(row)
    return row


def save(a, cfg, state):
    a.info["ald_stage"] = state
    a.info["ald_mode"] = "geometry" if cfg.geometry_only else "SevenNet"
    a.info["status"] = "GEOMETRY_ONLY" if cfg.geometry_only else state
    dump(cfg.out / "summary.json", {"stage": state, **summary(a)})
    dump(cfg.out / "network.json", network(a))
    snapshot(cfg.out / "final.xyz", a)


def check_ligands(inv, al, expected, anchors):
    if (
        sum(owner == al for owner, _ in inv.methyl.values()) != expected
        or not set(anchors) <= inv.near[al]["O"]
    ):
        raise RuntimeError(
            "Unexpected relaxed fragment. Inspect region.json and final.xyz."
        )


def saturate(a, calc, cfg):
    resume = a.info.get("ald_stage") == "first"
    if resume and cfg.stage == "first":
        raise ValueError("Continue the first DMA with saturate")
    if not resume:
        if "C" in a.symbols:
            raise ValueError(
                "Start from a clean hydroxylated surface or a first-stage checkpoint"
            )
        if not inventory(a).oh:
            raise ValueError("No hydroxyls on the starting slab")
        # A completed anneal or a tma-start surface has already been relaxed.
        if a.info.get("ald_stage") != "anneal" and a.info.get("status") != "RELAXED":
            relax_stage(a, cfg.out / "surface", calc, cfg)
            audit(a)
        a.info["ald_cycle"] = int(a.info.get("ald_cycle", 0)) + 1
    rules = Rules(pair_weight=0.0, trials=cfg.trials)
    initial = a.copy()
    count = 1 if resume else 0
    incoming = gas = empty = 0
    groups = joint = fire = largest = work = 0
    start = perf_counter()
    inv = inventory(a)
    record(cfg.out, a, count, "resume" if resume else "start", 0, inv)
    search = None
    guard = (
        cfg.max_events if cfg.max_events is not None else max(256, 2 * len(inv.oh) + 2)
    )
    while count < guard:
        rng = np.random.default_rng([cfg.seed, int(a.info["ald_cycle"]), count, empty])
        # Inspect all existing DMA donors again after every accepted relaxation.
        if search is None:
            b, r = exchange(a, rules, rng, limit=1, inv=inv)
            if not r["events"]:
                search = Search(a, inv, rules)
        else:
            # A failed pose pass did not change the geometry. The sequential
            # exchange rule is deterministic with exchange_weight=1.
            r = {"events": []}

        if r["events"]:
            expected = 1
        else:
            left = guard - count
            b, r = search.attempt(rng, min(cfg.batch_size or left, left), cfg.radius)
            if not r["events"]:
                empty += 1
                dump(cfg.out / f"empty_{count:04}_{empty}.json", r)
                if empty < cfg.patience:
                    continue
                if not resume and incoming == 0:
                    raise RuntimeError(
                        "Cannot place the first DMA. Inspect the surface and empty passes."
                    )
                balanced(initial, a, "TMA", incoming, gas)
                total_tma = incoming + int(resume)
                total_ch4 = gas + int(resume)
                counts = summary(a)
                if (
                    counts["C"] != 3 * total_tma - total_ch4
                    or counts["CH3"] != counts["C"]
                ):
                    raise RuntimeError("Methyl count does not close the TMA half-cycle")
                a.info["ald_inlet"] = total_tma
                a.info["ald_methane"] = total_ch4
                dump(
                    cfg.out / "stop.json",
                    {
                        "reason": "no_new_event",
                        "event_guard": guard,
                        "batch_size_limit": cfg.batch_size,
                        "largest_batch": largest,
                        "TMA_groups": groups,
                        "multi_TMA_groups": joint,
                        "local_relaxations": groups + gas - incoming
                        if calc is not None
                        else 0,
                        "fire_steps": fire,
                        "atoms_x_fire_steps": work,
                        "saturation_seconds": perf_counter() - start,
                        "empty_passes": empty,
                        "TMA_cycle": total_tma,
                        "CH4_TMA_half_cycle": total_ch4,
                        "TMA_this_run": incoming,
                        "CH4_this_run": gas,
                        "resumed_first": resume,
                    },
                )
                save(a, cfg, "saturated")
                return
            n = len(r["events"])
            groups += 1
            joint += int(n > 1)
            largest = max(largest, n)
            for event in r["events"]:
                al = event["product_indices"][0]
                if b.symbols[al] != "Al" or al < len(a) - n:
                    raise RuntimeError("Inconsistent DMA insertion")
                b.arrays["ald_Al"][al] = int(a.info["ald_cycle"])
            incoming += n
            expected = 2
        search = None
        events = r["events"]
        centres = [ev["product_indices"][0] for ev in events]
        if not set(centres) <= deposited(b):
            raise RuntimeError("A substrate Al was assigned a film reaction")
        first_group = count == 0
        count += len(events)
        empty = 0
        gas += len(events)
        folder = cfg.out / f"{count:04}_{'DMA' if expected == 2 else 'MMA'}"
        folder.mkdir()
        dump(folder / "event.json", r)
        b.info["status"] = "UNRELAXED"
        report = local_relax(b, centres, folder, calc, cfg, compare=first_group)
        fire += report["fire_steps"]
        work += report["fire_steps"] * report["evaluated"]
        if "before" in report:
            comparison = {key: report[key] for key in ("before", "after")}
            dump(cfg.out / "first_force_check.json", comparison)
            if any(v["exceeds_fmax"] for v in comparison.values()):
                print(
                    "Warning: cropped force difference exceeds fmax. Check buffer or use --region full."
                )
        inv = audit(b)
        if expected == 1:
            check_exchange(b, events)
        for event in events:
            al, *anchors = event["product_indices"]
            check_ligands(inv, al, expected, anchors)
        balanced(initial, b, "TMA", incoming, gas)
        a = b
        record(
            cfg.out,
            a,
            count,
            "batch" if len(events) > 1 else events[0]["path"],
            len(events),
            inv,
        )
        if cfg.stage == "first":
            save(a, cfg, "first")
            return
    dump(cfg.out / "stop.json", {"reason": "event_limit", "events": count})
    raise RuntimeError(
        "Event limit reached before saturation. No saturated snapshot was issued."
    )


def compare(a, calc, cfg):
    """Share one relaxed substrate and calculator. Each arm owns its own atoms."""
    if "C" in a.symbols or not inventory(a).oh:
        raise ValueError("Comparison requires a hydroxylated, carbon-free slab")
    if (
        a.info.get("ald_stage") != "anneal"
        and a.info.get("status") != "RELAXED"
        and calc is not None
    ):
        relax_stage(a, cfg.out / "shared_surface", calc, cfg)
        audit(a)
    snapshot(cfg.out / "baseline.xyz", a)
    failed = []
    for name, size in (("sequential", 1), ("batch", cfg.batch_size)):
        run = copy(cfg)
        run.out = cfg.out / name
        run.batch_size = size
        run.stage = "saturate"
        run.out.mkdir()
        dump(run.out / "config.json", vars(run))
        try:
            saturate(a.copy(), calc, run)
        except (RuntimeError, ValueError, FloatingPointError) as exc:
            failed.append(name)
            dump(run.out / "failure.json", {"error": str(exc)})
            continue
        stop = json.loads((run.out / "stop.json").read_text())
        summary_row = json.loads((run.out / "summary.json").read_text())
        row = {
            "method": name,
            "seed": cfg.seed,
            "mode": "geometry" if calc is None else "SevenNet",
            **stop,
            **summary_row,
        }
        with (cfg.out / "comparison.csv").open("a", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(row))
            if not f.tell():
                writer.writeheader()
            writer.writerow(row)
    if failed:
        raise RuntimeError(f"Incomplete comparison. Inspect {failed}")


def water(a, calc, cfg):
    b, events = replace_all(a, np.random.default_rng(cfg.seed))
    methane = int(a.info["ald_methane"]) + len(events)
    if methane != 3 * int(a.info["ald_inlet"]):
        raise RuntimeError("Full hydrolysis must close the CH4 balance")
    dump(
        cfg.out / "water.json",
        {
            "H2O_in": len(events),
            "CH4_out": len(events),
            "CH4_cycle": methane,
            "events": events,
        },
    )
    record(cfg.out, a, 0, "saturated", 0)
    relax_stage(b, cfg.out / "hydrolysis", calc, cfg)
    audit(b)
    balanced(a, b, "H2O", len(events), len(events))
    record(cfg.out, b, 1, "hydrolysis", len(events))
    save(b, cfg, "water")


def anneal(a, calc, cfg):
    a.calc = calc
    record(cfg.out, a, 0, "water", 0)
    dump(cfg.out / "network_before.json", network(a))
    n = round(cfg.ramp_ps * 1000 / cfg.dt_fs)
    hold = round(cfg.hold_ps * 1000 / cfg.dt_fs)
    stats = ramp(
        a,
        cfg.out,
        np.random.default_rng(cfg.seed),
        300.0,
        600.0,
        cfg.dt_fs,
        n,
        hold,
        validate=validate,
    )
    a.info["status"] = "MD_ENDPOINT"
    snapshot(cfg.out / "hot.xyz", a)
    dump(
        cfg.out / "md.json", dict(stats, ramp_steps=n, hold_steps=hold, target_K=600.0)
    )
    dump(cfg.out / "network_hot.json", network(a))
    relax_stage(a, cfg.out / "quench", calc, cfg)
    audit(a)
    record(cfg.out, a, 1, "anneal", 0)
    save(a, cfg, "anneal")


def main(argv=None):
    cfg = parse(argv)
    a = read(cfg.input, index=-1, format="extxyz")
    a.calc = None
    a.set_momenta(None)
    audit(a)
    state = a.info.get("ald_stage")
    allowed = {
        "first": (None, "anneal"),
        "saturate": (None, "anneal", "first"),
        "compare": (None, "anneal"),
        "water": ("saturated",),
        "anneal": ("water",),
    }
    if state not in allowed[cfg.stage]:
        raise ValueError(
            f"Invalid transition {state} to {cfg.stage}. Use the previous final.xyz"
        )
    mode = "geometry" if cfg.geometry_only else "SevenNet"
    if state and a.info.get("ald_mode") != mode:
        raise ValueError("Do not mix geometry-only and MLIP checkpoints")
    if "ald_Al" not in a.arrays:
        if state:
            raise ValueError("Missing film atom tags in checkpoint")
        a.new_array("ald_Al", np.zeros(len(a), dtype=int))
    if any(a.symbols[i] != "Al" for i in deposited(a)):
        raise ValueError("Inconsistent Al tags")
    cfg.out.mkdir(parents=True, exist_ok=False)
    dump(cfg.out / "config.json", vars(cfg))
    snapshot(cfg.out / "input.xyz", a)
    calc = None
    if cfg.model:
        from sevenn.calculator import SevenNetCalculator

        opts = {"modal": cfg.modal} if cfg.modal else {}
        calc = SevenNetCalculator(model=cfg.model, device=cfg.device, **opts)
    driver = {
        "first": saturate,
        "saturate": saturate,
        "compare": compare,
        "water": water,
        "anneal": anneal,
    }[cfg.stage]
    try:
        driver(a, calc, cfg)
    except Exception as exc:
        dump(cfg.out / "failure.json", {"stage": cfg.stage, "error": str(exc)})
        raise


if __name__ == "__main__":
    main()
