"""ASE relaxation and post-water temperature ramp."""

from __future__ import annotations

import numpy as np
from ase import units
from ase.io import write
from ase.md.langevin import Langevin
from ase.optimize import FIRE


def relax(a, calc, folder, fmax, steps, *, validate=None):
    a.calc = calc
    if calc is None:
        return {}
    opt = FIRE(a, logfile=str(folder / "fire.log"), maxstep=0.10)
    ok = opt.run(fmax=fmax, steps=steps)
    force = float(np.linalg.norm(a.get_forces(), axis=1).max())
    energy = float(a.get_potential_energy())
    if not ok or not np.isfinite([force, energy]).all() or force > fmax:
        write(folder / "unconverged.xyz", a, format="extxyz", write_results=False)
        raise RuntimeError(f"Relaxation failed in {folder} (Fmax={force:.4f} eV/Å)")
    if validate is not None:
        validate(a)
    return {"energy_eV": energy, "fmax_eV_A": force, "steps": opt.nsteps}


def ramp(a, folder, rng, start, end, dt, nsteps, hold, *, validate=None):
    if a.calc is None or nsteps == 0:
        return {}
    # Maxwellian components. ASE clears momenta for FixAtoms.
    sigma = np.sqrt(a.get_masses() * units.kB * start)
    a.set_momenta(rng.standard_normal((len(a), 3)) * sigma[:, None])
    dyn = Langevin(
        a,
        timestep=dt * units.fs,
        temperature_K=start,
        friction=0.01 / units.fs,
        rng=rng,
        fixcm=False,
    )
    with (folder / "temperature.csv").open("w") as out:
        print("step,target_K,actual_K,potential_eV", file=out)
        for step in range(1, nsteps + hold + 1):
            target = start + (end - start) * min(step / nsteps, 1)
            dyn.set_temperature(temperature_K=target)
            dyn.run(1)
            temp = a.get_temperature()
            energy = a.get_potential_energy()
            if not np.isfinite([temp, energy]).all() or temp > max(start, end) * 10:
                raise RuntimeError(f"Unstable MD in {folder}, step {step}")
            print(step, target, temp, energy, sep=",", file=out)
            if step % 10 == 0 or step == nsteps + hold:
                if validate is not None:
                    validate(a)
                write(
                    folder / "md.xyz",
                    a,
                    format="extxyz",
                    append=True,
                    write_results=False,
                )
    a.set_momenta(None)
    return {"md_steps": nsteps + hold, "last_temperature_K": float(temp)}
