# 3 nm × 3 nm 셀에서 첫 TMA 한 분자 확인하기

`tma-start`는 기판마다 말단 OH 하나를 고르고 TMA 한 분자를 놓은 뒤 정지한다. 모델을 지정하면 기판, 기체 TMA, 기판과 TMA를 합친 구조를 각각 완화한다. 리간드 교환을 강제하거나 H₂O 펄스, MD, 다음 사이클로 넘어가지 않는다. 기존 성장 명령 `tma-grow`와 독립적이다.

## 준비

이미 SevenNet을 쓰는 Python 환경에서 설치한다. 체크포인트는 직접 지정한다.

```bash
git clone --single-branch --branch research/tma-h2o-growth https://github.com/Gubonwook/memo.git
cd memo/tma-ald-mlip
python -m pip install -e .
```

## 단계별 확인

각 명령은 처음부터 시작한다. 출력 경로는 새 디렉터리로 지정한다. 아래 명령은 예시이며, 이 초안에는 계산 결과가 포함되어 있지 않다.

1. 먼저 셀과 OH만 생성한다. `cell.json`에서 면적, 변형률, 고정 원자 수, OH 수를 확인한다. `surface.xyz`에서 주기 경계, 표면 종결, OH 위치를 확인한다.

```bash
tma-start --material both --until build --geometry-only --out work/01_cells
```

2. 기판만 완화해 `01_surface/initial.xyz`와 `final.xyz`를 비교한다. `sites.json`의 `terminal_O`는 위쪽이 열린 말단 OH의 산소 번호다. 완화 후 OH가 사라지거나 표면이 크게 재구성되면 우선 기판과 모델 적용 범위를 검토한다.

```bash
MODEL=/path/to/checkpoint.pth
tma-start --material both --until surface --model "$MODEL" --device cuda --out work/02_surface
```

3. 첫 TMA를 확인한다. `--geometry-only`는 완화와 에너지 평가를 모두 건너뛴다. 두 명령은 OH 선택 시점의 구조가 달라서 선택한 원자 번호가 다를 수 있다. 필요하면 한 기판만 지정하고 `--oxygen`에 해당 기판의 산소 번호를 준다. 원자 번호는 0부터 시작한다.

```bash
tma-start --material both --until adsorb --geometry-only --out work/03_pose
tma-start --material both --until adsorb --model "$MODEL" --device cuda --out work/04_contact
```

다중 모달 체크포인트에는 학습 설정에 맞는 `--modal`을 추가한다. 두 기판에는 같은 모델과 설정을 사용한다. 기본 FIRE 종료 기준은 0.05 eV/Å, 최대 600 스텝이다.

## 어느 단계에서 바뀌었는지 찾기

| 경로 | 확인 항목 |
|---|---|
| `config.json`, `comparison.csv` | 입력 옵션과 두 기판의 결과. 실패한 기판은 `failures.json`에 기록 |
| `Al2O3/` 또는 `SiO2/` 아래 `cell.json` | 원래 면내 격자, 변형률, 해리된 각 물에 대응하는 원자 번호 |
| `01_surface/` | TMA가 없는 기판의 완화 전후와 OH 목록 |
| `02_gas_TMA/` | 기체 TMA에서 메틸기 3개가 유지되는지 확인 |
| `03_TMA/` | 같은 원자 순서의 `initial.xyz`, `final.xyz`, `relax.json`. 완화가 실패하면 `failed.xyz`와 `failure.json` 확인 |
| `contact.json` | O, H, Al, C 번호와 O–Al, O–H, Al–C, H–C 거리의 전후 변화, 메틸 브리지 및 배치 시도 |

기본값은 셀 중앙과 가장 가까운 접근 가능한 말단 OH다. O–Al 초기 거리는 2.65 Å다. 같은 자리에서 회전과 기울기를 바꾸며 충돌 검사를 통과하는 첫 자세 하나만 채택한다. 실패해도 다른 자리로 자동 이동하지 않는다.

- `placed_only`는 초기 좌표만 만든 상태다.
- `intact_contact`는 기존 O–H, 원래 메틸기 세 개, 목표 O–Al 거리 1.60–2.85 Å를 유지한 경우다. 이때만 같은 모델로 구한 E(결합계) − E(기판) − E(TMA)를 eV 단위로 보고한다.
- `proton_moved`, `ligand_changed`, `outside_target_contact`는 각각 O–H 배정 변화, 메틸기 변화, 목표 거리 범위 이탈을 뜻한다. 좌표와 거리를 확인해야 한다. 거리 판정만으로 반응이나 탈착을 확정할 수 없다.

## 초기 가정과 한계

- α-Al₂O₃(0001)와 α-quartz SiO₂(001) 결정 모델이다. 기본 면적 9 nm², xy 주기 경계, 산화막 최소 요청 두께 10 Å, 하단 3.5 Å 고정, 상부 진공 40 Å다.
- 정확한 정사각형을 만들기 위해 면내 격자를 변형한다. `--native`는 원래 격자를 보존하며 면적과 각도가 달라진다. 에너지를 해석하기 전에 변형률 의존성을 별도로 확인한다.
- 기본 `--waters 23`은 상부에 OH와 격자 O의 H를 쌍으로 배치하는 초기화다. 목표는 46 OH, 즉 5.11 OH/nm²다. 실제 접근 가능한 자리 수와 완화 후 OH 수는 달라질 수 있다. `--seed 7`은 초기 배치 재현용이다.
- 한 자리의 국소 완화는 디버깅용이다. 비정질 표면, 흡착 통계, 반응 장벽, 포화 피복률, GPC는 이 단계의 검증 범위 밖이다.
