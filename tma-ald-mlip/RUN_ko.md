# 처음 실행하는 순서 — 따라 하기

이 프로젝트의 `.xyz`는 **아직 완화되지 않은 초기 좌표**야. 표면을 먼저
완화하고 TMA도 **기체 상태에서 따로** 완화한 다음, 둘을 조립해야 에너지
차이를 일관되게 계산할 수 있어.

## 0단계: 프로젝트 설치

```bash
git clone -b research/tma-ald-mlip-20261130 https://github.com/Gubonwook/memo.git
cd memo/tma-ald-mlip
python -m venv .venv
source .venv/bin/activate
pip install -e '.[mace,test]'
python -m pytest -q
```

처음에는 MACE를 권장해. 코드 설치/ASE 연동 사례가 많고 단일 GPU에서
시작하기 좋아. 꼭 Matbench Discovery Top-20 중 한 모델을 쓰고 싶다면
아래 SevenNet-Omni-i12 또는 ORB v3를 선택하면 돼. **MACE-MPA-0 자체는
앞에서 비교한 Top-20 모델에 포함된 버전이 아님**을 구분해 줘.

## 1단계: `.xyz` 파일을 보고 표면과 TMA 확인

```bash
tma-ald generate --out examples --repeat 2
```

- `examples/Al2O3/surface_oh_initial.xyz`: α-Al₂O₃ slab + terminal OH 1개
- `examples/SiO2/surface_oh_initial.xyz`: α-quartz slab + terminal OH 1개
- `examples/gas/tma_initial.xyz`: TMA 1개
- `examples/gas/ch4_initial.xyz`: CH₄ 1개
- `examples/*/*PREVIEW_unrelaxed.xyz`: 반응 전/후 그림을 미리 보기 위한 파일

표면은 `[True, True, False]` PBC이고, 기체는 비주기야.
예제는 출발점일 뿐이니, 실제 공정의 수산기 밀도·비정질화·결함을
반영한 slab를 쓰려면 이 단계에서 교체하거나 `structures.py`를 수정해.

## 2단계: 기판과 기체 분자 각각 relaxation

```bash
CUDA_VISIBLE_DEVICES=0 tma-ald relax-refs \
  --inputs examples --work work/mace_1 \
  --backend mace --model medium-mpa-0 \
  --device cuda --fmax 0.05 --steps 600
```

반드시 `work/mace_1/references.json`에서 네 구조(TMA, CH₄,
Al₂O₃–OH, SiO₂–OH)의 `converged`가 전부 `true`인지 확인해.
하나라도 `false`면 로그를 확인하고 더 많은 step 또는 더 좋은 초기
구조를 준비한 다음 **새 work 디렉터리**에서 다시 실행해.

## 3단계: 계산된 구조로 흡착 구조 세트 재생성

```bash
tma-ald assemble --work work/mace_1
```

각 표면에 다음 두 파일이 자동으로 생겨.

1. `tma_adduct_initial.xyz`: OH 위로 접근한 TMA (물리 흡착/배위 전구체)
2. `mma_product_initial.xyz`: OH의 H 제거 후 surface–O–Al(CH₃)₂

동시에 기체 CH₄가 별도 파일로 있어. 둘을 합치면 반응 전/후
원소 수가 정확히 맞아. 좌표를 OVITO/VESTA에서 보고 원자간 충돌이나
비현실적 결합이 있으면 그 상태에서 수정해 줘.

## 4단계: TMA 흡착 및 반응 후 표면 relaxation

```bash
CUDA_VISIBLE_DEVICES=0 tma-ald relax-complexes \
  --work work/mace_1 --device cuda \
  --fmax 0.05 --steps 600
```

최적화된 파일과 `complexes.json`이 생성돼. 수렴이 불충분하거나
TMA가 떨어져 나가면 그 구조로 에너지 비교하면 안 돼. 다른 초기
접근 배향/사이트/반응 후 geometry를 시도해야 해.

## 5단계: 에너지 차이 계산

```bash
tma-ald analyze --work work/mace_1
```

`work/mace_1/reaction_energies.json`에 **eV** 단위로 기록돼.

- `adsorption_ev`: TMA 흡착에너지
- `ligand_exchange_from_adduct_ev`: 이미 흡착된 TMA에서 CH₄가 떨어지는 반응 에너지
- `overall_exchange_ev`: 기체 TMA부터 CH₄ 탈리까지의 전체 반응 에너지

에너지는 **0 K 퍼텐셜 에너지**야. 100–300°C ALD 공정에서의 자유에너지나
활성화 장벽이 아니야. 반응속도가 목적이라면 뒤에 NEB가 필요해.

## 상위권 MLIP로 바꾸려면

```bash
pip install -e '.[sevennet]'
CUDA_VISIBLE_DEVICES=1 tma-ald relax-refs \
  --inputs examples --work work/sevennet_1 \
  --backend sevennet --model 7net-omni-i12 --device cuda
```

뒤에는 `assemble`, `relax-complexes`, `analyze`를 동일한
`--work work/sevennet_1` 경로로 반복해.

각 모델에 대해 네 구조 전체를 **똑같은 MLIP**로 다시 계산해야 해.
예를 들어 MACE의 TMA 에너지를 SevenNet의 slab 에너지에서 빼면 안 돼.

## 자주 생기는 문제

| 증상 | 우선 확인할 것 |
|---|---|
| `.xyz`를 열었는데 진공이 보이지 않음 | extended XYZ의 `Lattice`와 PBC를 가져왔는지 |
| 계산이 계속 미수렴 | slab OH 위치, 고정층, 처음 접근거리, 모델의 표면/분자 학습 범위 |
| `assemble`에서 멈춤 | 참조 네 구조가 모두 `converged: true`인지 |
| GPU 메모리 부족 | 한 GPU에서 한 구조씩 실행, 다른 모델/스텝 수 조정 |
| 모델별 ΔE 차이가 매우 큼 | 에너지 기준·기체 참조·표면 상태·학습 분포 및 DFT single-point 검증 |
| 반응 장벽이 필요함 | ΔE만으로는 구할 수 없으며 NEB/TS 계산이 별도로 필요 |

