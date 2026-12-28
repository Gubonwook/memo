# TMA/H₂O Al₂O₃ growth with SevenNet and ASE

**[3 nm × 3 nm TMA 포화와 국부 완화 → 전체 가수분해 → 600 K MD](STEP_3NM_ko.md)** · `tma-step`

**[3 nm × 3 nm 두 기판에서 첫 TMA 한 분자 확인하기](START_3NM_ko.md)** · `tma-start`

**[성장 모델 실행법과 검증 범위](GROWTH_ko.md)** · [확장 방법](GROWTH_ko.md#extensions) · [cycle driver](src/ald_mlip/engine.py) · [TMA/H₂O](src/ald_mlip/tma_water.py) · [surface reactions](src/ald_mlip/pulses.py) · [relaxation and MD](src/ald_mlip/dynamics.py)

The default TMA pulse now includes a separate DMA → MMA exchange pass. Local vertical clearance replaces the old global height window. See [reaction controls and composition checks](GROWTH_ko.md) and [the comparison script](scripts/compare_exchange.py). Dry bridge opening and OH condensation are opt-in.

Use `tma-grow` for repeated pulses on a hydroxylated slab. Geometric rules generate ligand-exchange products. SevenNet provides forces for relaxation and post-water MD. Start with a geometry check from this directory.

```bash
python -m pip install -e .
tma-grow examples/Al2O3/multi_oh.xyz --geometry-only --cycles 2 --out work/preview
```

The `tma-ald` single-reaction workflow is documented below. For growth, use the multi-OH input or your own relaxed slab.

# TMA adsorption / first ligand exchange on Al₂O₃ and SiO₂ — MLIP starter workflow

> **Research prototype, NOT a DFT-validated ALD reaction data set.** The committed `.xyz`
> files are constructed, **unrelaxed guesses**. No calculated adsorption/reaction energies
> or barriers are claimed. See [한국어 연구 보고서](REPORT_ko.md) before using the results.

This repository generates extended XYZ (`.xyz`) files with periodic cells, prepares
relaxations of gas molecules and hydroxylated oxide surfaces, and calculates a
**balanced** energy cycle for the first TMA ligand-exchange event:

```text
≡M–OH (surface) + Al(CH3)3 (gas)
    → [≡M–OH···Al(CH3)3] (adsorbed precursor)
    → ≡M–O–Al(CH3)2 (surface) + CH4 (gas)
```

Here `M` is a surface Al or Si atom. This is a **site model**, not a claim that
the real ALD film has a single OH or adopts these particular terminations.

Regenerate reference inputs with `tma-ald generate --out new_inputs` and relax them in a fresh work directory. The reference surface now contains one dissociated water molecule with a second proton on a lattice O. The existing `mma_product` filename is retained for compatibility. Its one-exchange product is DMA, O–Al(CH₃)₂.

## What ships

| System | Bulk prototype | Surface direction | Generated files |
|---|---|---|---|
| Al₂O₃ | α-corundum, R-3c | (0001) in conventional hexagonal setting | pristine slab, terminal OH slab, adduct preview, exchange product preview |
| SiO₂ | α-quartz, P3₁21 | (001) | pristine slab, terminal OH slab, adduct preview, exchange product preview |
| Gas | TMA monomer and CH₄ | nonperiodic | separate `tma_initial.xyz`, `ch4_initial.xyz` |

`.xyz` files are **ASE extended XYZ**: the cell, periodic boundaries, named site indices,
and bottom-layer `FixAtoms` constraints are preserved. They can be opened in OVITO,
ASE, and VESTA (check cell/PBC when importing).

## Installation

Python 3.10+ and a dedicated virtual environment recommended:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e '.[test,mace]'
```

Or use an alternative pretrained model among the Matbench Discovery leaders:

```bash
pip install -e '.[test,sevennet]'
# OR
pip install -e '.[test,orb]'
```

The model weights are **downloaded by their respective MLIP packages on first use**.
No large pretrained checkpoint is committed. Before a production job, inspect
the chosen model's element coverage, reference DFT level and license.

## Five ordered steps (run them in this order)

### 0. Generate / inspect the inputs

```bash
tma-ald generate --out examples --repeat 2
python -m pytest -q
```

The committed previews are for **viewing only**. The real adduct and product inputs
must be built *after* relaxed OH surfaces and relaxed gas TMA are available.

### 1. Relax isolated gas precursors and each OH surface

Example with a real pretrained model (MACE-MPA-0):

```bash
CUDA_VISIBLE_DEVICES=0 tma-ald relax-refs \
  --inputs examples --work work/mace_mpa0 \
  --backend mace --model medium-mpa-0 --device cuda \
  --fmax 0.05 --steps 600
```

**Do not proceed** if `work/mace_mpa0/references.json` reports any
`"converged": false`. Inspect `*.traj`/`*.log`; try more steps or refine the slab.
On a CPU-only workstation, use `--device cpu` (slow for a large slab).

### 2. Build adsorption and exchange-product poses using the relaxed references

```bash
tma-ald assemble --work work/mace_mpa0
```

This writes `tma_adduct_initial.xyz` and `mma_product_initial.xyz` under **each**
material in `work/mace_mpa0`. The methane byproduct remains a separately relaxed
gas molecule. Open the structures and inspect bonds/steric clashes before proceeding.

### 3. Relax adsorption complex and surface product separately

```bash
CUDA_VISIBLE_DEVICES=0 tma-ald relax-complexes \
  --work work/mace_mpa0 --device cuda --fmax 0.05 --steps 600
```

Check `work/mace_mpa0/complexes.json`. Relaxation is local: it is **not** a reaction
path search. For each surface, try different TMA orientations and OH sites in a
research study; these starter files use only **one** guessed geometry per system.

### 4. Calculate balanced adsorption / reaction energies

```bash
tma-ald analyze --work work/mace_mpa0
```

Output `work/mace_mpa0/reaction_energies.json` contains:

```text
E_ads = E(adduct) - E(surface-OH) - E(TMA_gas)
ΔE_ligand = E(surface-O-Al(CH3)2) + E(CH4_gas) - E(adduct)
ΔE_total = E(surface-O-Al(CH3)2) + E(CH4_gas)
           - E(surface-OH) - E(TMA_gas)
Check: ΔE_total = E_ads + ΔE_ligand
```

All energies are eV **for the chosen supercell/reaction**, not per atom.
Negative values are exothermic; no ZPE, entropy, gas pressure or finite-T free
energy is included. **No transition-state barrier** is computed.

### 5. Repeat with another model *in a separate work directory*

```bash
CUDA_VISIBLE_DEVICES=1 tma-ald relax-refs \
  --inputs examples --work work/sevennet_i12 \
  --backend sevennet --model 7net-omni-i12 --device cuda
tma-ald assemble --work work/sevennet_i12
CUDA_VISIBLE_DEVICES=1 tma-ald relax-complexes --work work/sevennet_i12 --device cuda
tma-ald analyze --work work/sevennet_i12
```

ORB is also supported via `--backend orb` (defaults to the OMat-trained conservative
ORB v3). **Do not subtract energies from different calculators or different
reference-energy conventions**. The more reliable screening strategy is to
compare *reaction-energy differences* across models and then validate selected
structures and barriers with periodic DFT.

## Developer smoke tests (NOT science)

For a small CLI-level plumbing test without downloading MLIP weights, the backend
`lj-test` exists. It is a generic Lennard-Jones potential, **not chemically valid**.
`analyze` deliberately refuses to publish energies for this backend.

```bash
python -m pytest -q
```

## Scientific validity checklist

1. Replace alpha crystal slabs with validated hydroxylated γ-/amorphous Al₂O₃ and
   amorphous or appropriately prepared SiO₂ if modeling a real ALD sample.
2. Set realistic OH density, both-sided slab passivation, thickness, lateral cell,
   vacuum, fixed region; test convergence of these choices.
3. Inspect dangling bonds, net slab polarity and every proton transfer site.
4. Optimize **several** adsorption poses; starting positions can relax to a different
   endpoint or desorb.
5. Perform DFT single-point checks; carefully handle PBE/PBE+U and gas-phase TMA
   monomer/dimer reference conventions, long-range dispersion and charge transfer.
6. For a **barrier**, find the actual intermediate and transition state using NEB
   / dimer method and confirm one imaginary frequency. ΔE ≠ activation energy.
7. Later H₂O half-cycles need *their own* balanced surface + H₂O structures.

## Sources / model documentation

- Crystal lattice / coordinates: [corundum](https://solsa.crystallography.net/rod/8100050.html),
  [α-quartz](https://doi.org/10.1524/zkri.2009.1219).
- TMA ligand-exchange chemistry on hydroxylated alumina:
  [J. Phys. Chem. C](https://doi.org/10.1021/acs.jpcc.5b02382).
- [MACE foundation model](https://mace-docs.readthedocs.io/en/latest/guide/foundation_models.html),
  [SevenNet pretrained models](https://github.com/MDIL-SNU/SevenNet/blob/main/docs/source/user_guide/pretrained.md),
  [ORB calculator](https://github.com/orbital-materials/orb-models/blob/main/README.md),
  [ASE optimization](https://ase.gitlab.io/ase/ase/optimize.html).
- [Matbench Discovery](https://github.com/janosh/matbench-discovery).
