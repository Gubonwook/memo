"""Reproduce the three geometry-only controls in GROWTH_ko.md from the package root."""

import argparse
import csv
from collections import Counter
from pathlib import Path

from ase.io import read, write

from ald_mlip.growth import parse, run


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--seeds", type=int, nargs="+", default=[7, 19, 42])
    cfg = p.parse_args()
    cfg.out.mkdir(parents=True, exist_ok=False)
    source = Path(__file__).resolve().parents[1] / "examples/Al2O3/multi_oh.xyz"
    slab = read(source)
    slab.cell[2, 2] += 40.0
    start = cfg.out / "tall.xyz"
    write(start, slab, format="extxyz")
    with (cfg.out / "comparison.csv").open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "seed",
                "exchange_weight",
                "condense",
                "added_Al",
                "added_O",
                "added_H",
                "net_O_per_Al",
                "DMA_to_MMA",
                "H2O_out",
            ]
        )
        for seed in cfg.seeds:
            for exchange, condense in [(0, 0), (1, 0), (1, 1)]:
                folder = (
                    cfg.out / f"seed_{seed}_exchange_{exchange}_condense_{condense}"
                )
                final = run(
                    parse(
                        [
                            str(start),
                            "--geometry-only",
                            "--cycles",
                            "5",
                            "--seed",
                            str(seed),
                            "--exchange-weight",
                            str(exchange),
                            "--condense",
                            str(condense),
                            "--out",
                            str(folder),
                        ]
                    )
                )
                with (folder / "summary.csv").open() as inp:
                    rows = list(csv.DictReader(inp))
                delta = Counter(final.symbols)
                delta.subtract(slab.symbols)
                balance = Counter(slab.symbols)
                for row in rows:
                    tma = int(row["accepted"]) if row["phase"] == "TMA" else 0
                    water = int(row["accepted"]) if row["phase"] == "H2O" else 0
                    net_water = water - int(row["H2O_out"])
                    methane = int(row["CH4"])
                    balance.update(
                        Al=tma,
                        O=net_water,
                        H=9 * tma + 2 * net_water - 4 * methane,
                        C=3 * tma - methane,
                    )
                if balance != Counter(final.symbols):
                    raise RuntimeError(f"Run-level gas balance failed in {folder}")
                writer.writerow(
                    [
                        seed,
                        exchange,
                        condense,
                        delta["Al"],
                        delta["O"],
                        delta["H"],
                        rows[-1]["net_O_per_Al"],
                        sum(int(r["DMA_to_MMA"]) for r in rows),
                        sum(int(r["H2O_out"]) for r in rows),
                    ]
                )
                f.flush()


if __name__ == "__main__":
    main()
