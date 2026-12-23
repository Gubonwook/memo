"""ASE cycle engine, with no precursor, ligand or substrate chemistry defaults."""

from __future__ import annotations

import csv
import json
from functools import partial
from importlib.metadata import version

import numpy as np
from ase.constraints import FixAtoms
from ase.io import read, write

from .dynamics import ramp, relax
from .process import Process, Study
from .slab import fixed


def dump(path, obj):
    path.write_text(json.dumps(obj, indent=2, default=str, allow_nan=False) + "\n")


def snapshot(path, a):
    write(path, a, format="extxyz", write_results=False)


def load_slab(cfg, process):
    a = read(cfg.slab, index=-1)
    if cfg.xy_only:
        a.pbc = [True, True, False]
    a.calc = None
    a.info.clear()
    a.set_momenta(None)
    if cfg.fix_bottom > 0:
        z = a.positions[:, 2]
        locked = fixed(a) | set(np.flatnonzero(z <= z.min() + cfg.fix_bottom))
        a.set_constraint(FixAtoms(indices=sorted(locked)))
    process.validate(a)
    return a


def endpoint(a, folder, calc, cfg, process):
    snapshot(folder / "initial.xyz", a)
    process.validate(a)
    result = relax(a, calc, folder, cfg.fmax, cfg.steps, validate=process.validate)
    snapshot(folder / "final.xyz", a)
    process.audit(a)
    return result


def pulse(a, step, folder, calc, cfg, process, rng, allow, follow_rng):
    before = a.copy()
    events = []
    empty = 0
    stop = "-" if step.single_pass else "sweep_limit"
    folder.mkdir()
    for index in range(1, (1 if step.single_pass else cfg.sweeps) + 1):
        left = None if step.limit is None else step.limit - len(events)
        if left == 0:
            stop = "event_cap"
            break
        trial, record = process.propose(a, step, rng, left, allow)
        batch = record["events"]
        if left is not None and len(batch) > left:
            raise RuntimeError(f"{step.name} exceeded the accepted event limit")
        dest = folder if step.single_pass else folder / f"pass_{index:02}"
        dest.mkdir(exist_ok=step.single_pass)
        dump(dest / "events.json", batch if step.single_pass else record)
        if batch:
            result = endpoint(trial, dest, calc, cfg, process)
            if hasattr(process, "check_batch"):
                process.check_batch(trial, batch)
            dump(dest / "relax.json", result)
            a = trial
            events.extend(batch)
            empty = 0
        else:
            empty += 1
        if step.single_pass:
            break
        if len(events) == step.limit:
            stop = "event_cap"
            break
        if record["sites_before"] == 0:
            stop = "no_candidates"
            break
        if empty >= cfg.patience:
            stop = "no_fit"
            break
    # Optional local chemistry follows the last relaxed pass, even at the
    # incident-molecule cap. It consumes no extra pulse budget.
    if hasattr(process, "follow_up"):
        follow = process.follow_up(a, step, follow_rng, allow)
        if follow is not None:
            trial, record = follow
            dest = folder / "follow_up"
            dest.mkdir()
            snapshot(dest / "before.xyz", a)
            dump(dest / "events.json", record)
            if record["events"]:
                result = endpoint(trial, dest, calc, cfg, process)
                dump(dest / "relax.json", result)
                a = trial
                events.extend(record["events"])
    process.verify(before, a, step, events)
    return a, events, stop


def simulate(cfg, process: Process, *, study: Study | None = None):
    a = load_slab(cfg, process)
    rng, md_rng, local_rng, follow_rng = [
        np.random.default_rng(s) for s in np.random.SeedSequence(cfg.seed).spawn(4)
    ]
    out = cfg.out
    out.mkdir(parents=True, exist_ok=False)
    calc = None
    if cfg.model:
        from sevenn.calculator import SevenNetCalculator

        opts = {"modal": cfg.modal} if cfg.modal else {}
        calc = SevenNetCalculator(model=cfg.model, device=cfg.device, **opts)
    packages = ["ase", "numpy", "scipy"] + (
        ["sevenn", "torch"] if calc is not None else []
    )
    dump(
        out / "settings.json",
        dict(
            vars(cfg),
            process=process.name,
            study=None if study is None else type(study).__name__,
            versions={p: version(p) for p in packages},
        ),
    )
    area = float(np.linalg.norm(np.cross(*a.cell[:2])))
    mass = a.get_masses().sum()

    base = out / "0000_start"
    base.mkdir()
    dump(base / "relax.json", endpoint(a, base, calc, cfg, process))
    initial = cycle_start = a.copy()
    fields = None

    def report(cycle, phase, folder, events=None, stop="-"):
        nonlocal mass, fields
        events = [] if events is None else events
        snapshot(folder / "checkpoint.xyz", a)
        current = a.get_masses().sum()
        row = {
            "cycle": cycle,
            "phase": phase,
            "mode": "geometry" if calc is None else "SevenNet",
            "accepted": sum(not e.get("internal", False) for e in events),
            "stop": stop,
            "area_A2": area,
            "delta_mass_ng_cm2": (current - mass) * 16.60539067 / area,
            "slab_energy_eV": None if calc is None else float(a.get_potential_energy()),
        }
        extra = process.metrics(a, initial, cycle_start, phase, events, area)
        if row.keys() & extra.keys():
            raise ValueError("Process metrics cannot replace common columns")
        row.update(extra)
        if fields is None:
            fields = getattr(process, "columns", tuple(row))
        if set(row) != set(fields):
            raise ValueError("CSV columns must remain stable across stages")
        mass = current
        with (out / "summary.csv").open("a", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fields)
            if phase == "start":
                writer.writeheader()
            writer.writerow(row)
        if study is not None:
            study.observe(a.copy(), row.copy(), folder)
        if hasattr(process, "status"):
            print(process.status(row), flush=True)
        else:
            print(
                f"{cycle:04} {phase}: accepted={len(events)}, stop={stop}", flush=True
            )

    report(0, "start", base)
    process.check_start(a)
    for cycle in range(1, cfg.cycles + 1):
        cycle_start = a.copy()
        for step in process.steps(cycle):
            folder = out / f"{cycle:04}_{step.name}"
            allow = None if study is None else partial(study.allow, cycle, step.name)
            a, events, stop = pulse(
                a,
                step,
                folder,
                calc,
                cfg,
                process,
                local_rng if step.single_pass else rng,
                allow,
                follow_rng,
            )
            report(cycle, step.name, folder, events, stop)
        if calc is not None and cfg.ramp:
            folder = out / f"{cycle:04}_MD"
            folder.mkdir()
            stats = ramp(
                a,
                folder,
                md_rng,
                cfg.start_K,
                cfg.end_K,
                cfg.dt_fs,
                cfg.ramp,
                cfg.hold,
                validate=process.validate,
            )
            stats.update(endpoint(a, folder, calc, cfg, process))
            dump(folder / "md_relax.json", stats)
            report(cycle, "MD", folder)
    snapshot(out / "final.xyz", a)
    return a
