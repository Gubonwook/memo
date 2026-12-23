# TMA/H₂O Al₂O₃ 성장 모델

이 코드는 수산화된 산화물 표면에서 **반응 규칙으로 생성물 후보를 만들고 SevenNet의 힘으로 구조를 완화**한다. 먼저 한 사이클에서 반응 수, 잔류 C, 재생 OH, 결합 구조를 확인한 뒤 사이클을 늘리는 편이 좋다. 기체 충돌과 전이상태는 생략한다. 온도는 MD에만 적용한다. 기체 압력이나 초 단위 노출 시간에 따른 반응 속도를 예측할 수 없다.

## 1. 기존 SevenNet 환경에서 시작

```bash
git clone --single-branch --branch research/tma-h2o-growth \
  https://github.com/Gubonwook/memo.git
cd memo/tma-ald-mlip
python -m pip install -e .
tma-grow --help
```

설치된 SevenNet을 그대로 쓸 수 있다. 새 환경이라면 하드웨어에 맞는 PyTorch를 먼저 설치하고 `python -m pip install -e '.[sevennet,test]'`로 준비한다. 각 실행에는 새 출력 디렉터리를 쓴다.

### 빠른 배치 검사

```bash
tma-grow examples/Al2O3/multi_oh.xyz --geometry-only \
  --cycles 2 --seed 7 --out work/preview
```

252원자 예제는 기존 결정 슬랩 윗면의 Al 4개에 OH를 하나씩 두고 인접 표면 O 4개에 H를 더한 초기 구조다. 추가 조성은 물 4개와 같다. 78.46 Å²의 작은 셀에 초기 OH 후보가 8개 있다. 검증된 평형 피복률을 의미하지 않는다. 이 모드는 배치와 원자 수지만 확인하며 에너지 계산, 완화, MD를 모두 건너뛴다.

### 실제 체크포인트와 내 슬랩 사용

```bash
# 아래 두 경로를 본인 파일로 변경한다.
SLAB=/path/to/hydroxylated_slab.xyz
MODEL=/path/to/checkpoint.pth

tma-grow "$SLAB" --model "$MODEL" --device cuda \
  --cycles 1 --seed 7 --fmax 0.05 --steps 600 \
  --start-K 300 --end-K 473 --dt-fs 0.25 --ramp 200 --hold 200 \
  --out work/first_cycle
```

- 멀티모달 모델이면 기존 계산과 같은 `--modal`을 추가한다. 예를 들어 Omni의 mpa 모드는 `--model 7net-omni --modal mpa`로 지정한다. 단일 모드 체크포인트에는 생략한다. 기존 `tma-ald` 명령과 별도의 계산기 설정이다.
- 기존 `relax-refs` 출력인 `work/.../Al2O3/surface_oh_relaxed.xyz`도 읽을 수 있다. 이전 단일 OH 입력은 재생성을 권장한다. 새 `tma-ald generate`는 기준 슬랩에 H₂O 한 분자를 해리시켜 말단 OH와 인접 격자 O–H를 만든다. 예제 조성은 Al₉₆O₁₄₅H₂와 Si₃₆O₇₃H₂다. 이전에 완화한 단일 OH 기준 에너지를 새 구조와 섞지 않는다. 짝수 전자 수만으로 종단 안정성이 입증되지는 않는다.
- ASE가 읽는 마지막 프레임을 사용한다. 셀과 원소, 좌표, FixAtoms가 담긴 extxyz를 권장한다. 대상은 Al/Si/O/H 및 표면 Al–CH₃, Si–CH₃다. 자유분자, 지지체와 분리된 조각, 다른 탄소종을 제거하거나 별도로 검토한다.
- 성장 방향은 +z, 주기성은 xy다. POSCAR 등에서 셀을 확인하고 필요한 경우에만 `--xy-only`로 바꾼다. xy 셀의 두 수직 폭은 각각 7 Å 이상이어야 한다. z 좌표는 0 이상이고 상단까지 최소 2 Å를 남긴다. 장기 성장에는 처음부터 충분한 진공을 둔다.
- 입력의 FixAtoms를 유지한다. 추가로 하부 3 Å를 고정하려면 `--fix-bottom 3`을 쓴다. 고정된 O 또는 H는 OH 반응 후보에서 빠진다. 단위는 Å, eV, fs, K다.
- 구조를 이어가려면 성공한 사이클의 `final.xyz` 또는 마지막 MD 단계의 `checkpoint.xyz`를 새 입력으로 쓴다. 새 실행은 초기 완화와 TMA부터 시작하며 번호, 난수열, 누적량이 초기화된다. 반주기 중간에 중단된 계산의 정확한 재개 기능은 없다.

## 2. 반응과 포화 판정

| 단계 | 표면의 순반응 | 코드에서 바꾸는 원자 |
|---|---|---|
| TMA 단일 자리 | ≡M–OH + Al(CH₃)₃ → ≡M–O–Al(CH₃)₂ + CH₄ | H 1개를 빼고 Al(CH₃)₂ 추가 |
| TMA 인접 두 자리 | 2 ≡M–OH + Al(CH₃)₃ → (≡M–O)₂AlCH₃ + 2 CH₄ | H 2개를 빼고 AlCH₃ 추가 |
| TMA 후속 교환 | –O–Al(CH₃)₂ + M–OH → –O–Al(CH₃)–O–M + CH₄ | 기존 DMA에서 CH₃ 한 개와 이웃 OH의 H 한 개 제거 |
| 선택적 가교 개환 | M–O–M + Al(CH₃)₃ → M–O–Al(CH₃)₂ + M–CH₃ | 메틸기 하나를 기판으로 전달 |
| 물 | ≡Al–CH₃ + H₂O → ≡Al–OH + CH₄ | 메틸기 하나를 OH로 치환 |
| 선택적 축합 | 2 ≡Al–OH → ≡Al–O–Al≡ + H₂O | 서로 다른 Al의 말단 OH 두 개로 가교 O 형성 |

여기서 M은 Al 또는 Si다. 퍼지는 생성물만 남기고 기체를 장부에 기록하는 방식이다. 각 배치에서 표면과 출입 기체를 합쳐 원소별 개수를 검사한다. 단일 자리만 반복하면 Al 하나당 O가 두 개씩 늘어날 수 있다. Al₂O₃ 조성을 강제하지 않으므로 실제 ΔO/ΔAl, 수소 잔류량, 가교 비율을 같이 확인한다.

1. [pulses.py](src/ald_mlip/pulses.py)가 매 패스마다 xy 최소 이미지로 이웃을 찾는다. H를 가장 가까운 O/C에 하나씩 배정한다. O–H 1.23, C–H 1.30, Al–C 2.36, Al–O 2.35, Si–O 2.05 Å가 초기 판정값이다. 기본값 `--depth 0`은 자리별 수직 접근성을 검사한다. 양수인 `--depth 3`은 가장 높은 Al/Si에서 3 Å 아래까지로 제한하던 이전 탐색 방식을 선택한다.
2. TMA는 O–O 거리 2.30~3.35 Å, 높이차 ≤1.5 Å인 OH 쌍을 `--pair-weight 0.5`의 확률로 후보에 포함하고 단일 자리보다 먼저 시도한다. 남은 자리는 무작위 순서로 방문한다. 이 값은 실제 두 자리 반응 분율과 다르다.
3. 한 자리마다 최대 `--trials 12`개 방향을 검사한다. +z로 열린 공간과 새 원자들의 충돌을 확인한다. `--tma-probe 2.1`, `--water-probe 1.1` Å와 `--scale 0.88`은 조정 가능한 기하 파라미터다. 온전한 TMA의 접근 경로는 계산하지 않는다.
4. [engine.py](src/ald_mlip/engine.py)가 성공한 배치를 [FIRE](src/ald_mlip/dynamics.py)로 완화하고 다시 자리를 찾는다. 물 반주기도 같은 절차로 진행한다. 미수렴, 구조 분리, Al 또는 Si에 결합한 CH₃로 해석할 수 없는 탄소가 생기면 중단한다. 거리 기반 판정이므로 실패 구조도 직접 확인한다.
5. `--condense`는 기본 0이다. 0보다 크게 설정하면 물 반주기 후 가까운 말단 OH 쌍에 한 번씩 축합을 시도한다. O–O <3.3 Å, Al–Al 2.7~3.5 Å이고 한 Al은 한 번만 참여한다. 온도 의존 장벽을 모르는 상태에서 가교 효과를 비교하는 옵션이다.
6. 각 사이클에서 속도를 새로 뽑고 Langevin MD로 설정 온도를 올린 뒤 유지하고 다시 완화한다. 기본 200+200 스텝은 총 100 fs로 실행 확인용이다. `--ramp 0`은 유지 구간까지 생략한다. 등온 비교는 시작과 끝 온도를 같게 둔다.

| summary.csv의 stop | 해석 |
|---|---|
| no_candidates | 현재 탐색 범위와 결합 기준에 맞는 후보 소진 |
| no_fit | 연속 빈 패스 수가 `--patience`에 도달. 기본 2회 |
| sweep_limit | 최대 탐색 횟수 `--sweeps`에 도달. 기본 6회 |
| event_cap | 허용한 `--max-tma` 또는 `--max-water` 반응 수에 도달 |

어느 종료 조건도 실험적 포화를 보장하지 않는다. 특히 메틸기가 남는 경우 탐색 깊이와 입체 차단, 의도한 물 반응 상한을 구분한다.

### 후속 교환과 접근성

기본 설정에서는 TMA 공급 패스가 끝난 뒤, 물을 넣기 직전에 [후속 교환](src/ald_mlip/exchange.py)을 한 번 시도한다. TMA 공급 상한에 도달한 경우도 포함한다. 이 반응으로 새 Al을 넣지 않는다. 흡착 Al 하나에 메틸기 두 개가 배정되고 기존 O 결합이 있어야 한다. 표면에 남은 인접 M–OH가 H를 제공하며, 이 H와 메틸기 하나를 CH₄로 제거한다. 세 번째 리간드 제거와 물 펄스 중의 추가 교환은 이 모델에서 생략한다.

- `--exchange-weight 1`은 기하 조건을 만족하는 Al과 공여 OH 쌍을 전부 시도한다. 0은 후속 교환을 끈다. `--exchange-reach 3.6` Å는 Al과 공여 O 사이의 최대 거리다. O–O 2.30~3.45 Å, C–H 접근 거리 3.5 Å 이하를 사용한다. 문헌에서 보정한 확률이나 장벽은 아니다.
- 두 O에서 각각 1.82 Å 떨어진 위치로 Al을 최대 1.85 Å 이동하고 남은 메틸기를 회전시킨다. 고정 원자 이동, 충돌, 기존 Al–O 접촉 소실을 검사한다. 각 Al과 공여 OH는 중복 사용하지 않는다. SevenNet 모드에서는 성공한 배치를 재완화하고 두 Al–O 거리를 재검사한다.
- `accepted`는 유입 분자 수로 유지한다. `paired_TMA`는 직접 두 자리 반응, `DMA_to_MMA`는 후속 교환 수다. `CH4`에는 `CH4_follow_up`이 이미 포함된다. 별도로 더하지 않는다. `0001_TMA/follow_up/events.json`의 원자 번호는 그 폴더의 `before.xyz` 기준이다. `product_indices`는 삭제 후 번호다. `stop`은 공급 패스의 종료 사유이며 후속 교환 뒤에는 다시 공급하지 않는다.
- `OH_total`은 고정·비노출 자리까지 포함한 결합 기준 OH 수다. `OH_excluded = OH_fixed + OH_screened`이며 후보 수와 제외 수의 합은 전체 수와 같다. 한 자리의 +z 방향에 0.45 Å보다 높고 횡거리 `--site-probe 1.1` Å 이내인 원자가 있으면 입사 후보에서 뺀다. 그 자리 자체의 H는 제외한다. 후속 교환과 축합은 기체 유입이 없어 이동 가능한 OH 전체를 검토한다. 새 방식도 비스듬한 입사나 기공 내부 확산을 모델링하지 않는다.
- `bridging_CH3`는 두 개 이상 Al에 근접한 메틸기 수다. 접촉 목록은 유지하되 가장 가까운 금속에 한 번만 배정한다. 같은 거리라면 작은 인덱스를 우선한다. Si–C 판정은 2.10 Å이며 `Si_CH3`는 Al–CH₃ 가수분해에서 제외한다. 이 배정은 반응 장벽 계산을 대신하는 근사다.
- [무수산기 가교 개환](src/ald_mlip/opening.py)은 실험 옵션이다. `--bridge-opening 0`이 기본이다. 0보다 크게 주면 OH 반응 시도 후 같은 종류의 금속 두 개에 결합한 노출 O에 한해 개환을 시도한다. Si–O–Si와 Al–O–Al을 각각 지원한다. 한 M–O 결합을 끊고 한쪽에 Al(CH₃)₂를, 다른 쪽에 CH₃를 놓는다. `bridge_openings`에 집계하며 이 단계의 CH₄ 방출은 0이다. 혼합 가교, 모든 Al–O 해리 경로, Si–CH₃ 제거는 지원하지 않는다. 작은 모형의 연결 및 수지 검사만 거쳤다. 실제 기판의 구조와 에너지는 별도로 확인한다.

### 조성 비교 재현

```bash
python scripts/compare_exchange.py --out work/exchange_comparison
```

252원자 예제의 z 셀 길이를 40 Å 늘리고 시드 7, 19, 42에서 각각 5사이클을 반복했다. 아래 값은 시드별 최종값의 산술평균이다. `comparison.csv`에 각 실행의 값이 저장된다. 기하 배치만 사용했다. SevenNet, MD, 실험 성장률 검증은 포함하지 않았다.

| 후속 교환 가중치 | 축합 가중치 | 평균 ΔO/ΔAl | 평균 ΔH (셀당 원자 수) |
|---|---|---|---|
| 0 | 0 | 1.766 | +6.67 |
| 1 | 0 | 1.759 | +6.33 |
| 1 | 1 | 1.703 | +5.00 |

`added_O`, `added_H`, `added_Al`은 초기 구조 대비 순변화다. `net_O_per_Al`은 ΔO/ΔAl이며 Al 증가가 없으면 빈칸이다. 표면 OH도 포함하므로 벌크 막 조성으로 해석하지 않는다. 후속 교환은 각 활성 조건에서 시드 42에만 2회 일어났다. 축합을 켜면 시드마다 1회 발생했다. 수소 순증가가 남아 있으며, 이 비교로 파라미터를 보정하거나 Al₂O₃ 조성 수렴을 단정할 수 없다.

## 3. 분석과 검증

- `settings.json`에 인자와 패키지 버전, `summary.csv`에 단계별 반응 수, CH₄, 축합수, OH 후보 밀도, 메틸기, 총 C, 누적 Al, 직전 단계 대비 질량 변화와 슬랩 에너지가 저장된다. 조성이 다른 슬랩의 에너지 차이만으로 반응 에너지를 비교할 수 없다.
- `cycle_Al_equiv_A`는 이번 사이클의 추가 Al 수 × 50.980 × 1.66054 / (셀 면적[Å²] × 가정 밀도[g/cm³])다. 밀도 기본값은 3.0이다. 같은 사이클의 행들은 같은 Al 기여분을 포함하므로 마지막 행만 쓴다. `cumulative_Al_equiv_A`는 전체 누적값이다. 두 값 모두 화학량론적 Al₂O₃ 환산 두께이며 실제 표면 높이나 검증된 GPC와 다르다.
- `0001_TMA/pass_01/events.json`의 인덱스는 해당 패스 **반응 전** 0부터 시작하는 원자 순서다. 첫 패스는 이전 단계 체크포인트를 기준으로 한다. `initial.xyz`는 이미 생성물을 놓은 구조다. `final.xyz`는 완화 후 구조다. `fire.log`, `relax.json`, `0001_MD/temperature.csv`, `md.xyz`에서 수렴과 온도 이력을 확인한다.
- 한 모델 내에서 단일·이중 교환, 메틸기 가수분해의 대표 구조를 뽑아 DFT와 힘 및 균형 반응 에너지를 대조한다. 예를 들어 TMA 반응은 E(생성 표면) + n E(CH₄) − E(초기 표면) − E(TMA)이며 n은 1 또는 2다. 반응 속도가 필요하면 장벽과 노출량을 별도로 보정해야 한다.
- 초기 OH 밀도, 셀 면적, 난수 시드, `--depth`, `--pair-weight`, `--scale`에 따른 민감도를 먼저 확인한다. 그 다음 동일한 표면에서 물 반응 상한을 바꾸며 잔류 C를 비교한다.

## 4. 재현용 점검

```bash
python -m pytest -q
OMP_NUM_THREADS=2 tma-grow examples/Al2O3/frozen_layer_test.xyz \
  --model 7net-0 --fmax 0.08 --device cpu --ramp 10 --hold 10 --out work/smoke_al
OMP_NUM_THREADS=2 tma-grow examples/SiO2/isolated_silanol_test.xyz \
  --model 7net-0 --fmax 0.08 --device cpu --ramp 5 --hold 5 --out work/smoke_si
```

두 작은 구조는 실행 점검 전용이다. 첫 번째는 32원자로 절단하고 대부분을 고정한 알루미나 층이고, 두 번째는 9원자 Si(OH)₄의 OH 한 개만 열어 둔 구조다. 실제 막의 안정성이나 성장률 평가에는 충분한 두께의 표면과 검증된 체크포인트가 필요하다.

### 수정 전 버전의 CPU 실행 예시

이 표는 후속 교환과 접근성 변경 전 기록이다. SevenNet 0.13.0의 7net-0, ASE 3.30.0, PyTorch 2.8.0+cpu, seed 7을 사용했다. 32원자 예제에서 관찰한 한 사이클의 수지는 다음과 같다.

| 단계 | 반응 수 | 배출 CH₄ | 반응 후보 OH | 잔류 C | 완화 후 최대 힘 (eV/Å) |
|---|---:|---:|---:|---:|---:|
| 시작 | 0 | 0 | 4 | 0 | 0.074 |
| TMA | 3 | 3 | 1 | 6 | 0.071 |
| H₂O | 6 | 6 | 7 | 0 | 0.076 |
| MD 후 재완화 | 0 | 0 | 7 | 0 | 0.061 |

여기서는 단일 자리 교환만 일어나 Al 3개에 O 6개가 추가됐다. 이 결과만으로 Al₂O₃ 조성이나 장기 성장률을 주장할 수 없다. MD 20스텝은 5 fs이며 마지막 순간 온도는 약 256 K였다. 설정값 473 K에서의 평형 상태로 해석할 수 없다. 별도의 Si(OH)₄ 입력에서는 위 명령에 `--cycles 2`를 추가해 두 사이클이 끝나는 것을 확인했다.

<a id="extensions"></a>

## 5. 이후 공정과 영역별 분석을 추가할 때

현재 실행 대상은 **TMA/H₂O 기반 Al₂O₃**다. Hf 전구체의 반응 경로나 ASD 억제제의 특성은 가정하지 않았다. 기존 `tma-grow` 명령은 별도 설정 없이 그대로 동작한다.

| 변경할 내용 | 수정하거나 참고할 파일 |
|---|---|
| 공통 단계 반복, 종료, 체크포인트, CSV 기록 | [engine.py](src/ald_mlip/engine.py) |
| 공정별 단계와 분석을 연결하는 Python 인터페이스 | [process.py](src/ald_mlip/process.py)의 `Process`, `Step`, `Study` |
| TMA와 물의 반응 순서, 원자 수지, Al 환산 두께 | [tma_water.py](src/ald_mlip/tma_water.py) |
| TMA 반응 자리, 기하 구조, 입체 차단 | [pulses.py](src/ald_mlip/pulses.py) |
| 공통 슬랩 검사와 고정 원자 | [slab.py](src/ald_mlip/slab.py) |
| 힘 계산에 따른 완화와 MD | [dynamics.py](src/ald_mlip/dynamics.py) |

### 새 물질을 추가할 때

`Process` 인터페이스에 맞는 구현을 작성하고 `run(cfg, process=my_process)`로 전달한다. 기존 명령행은 TMA 전용이다. 공정에 따라 `steps(cycle)`에서 서로 다른 단계 목록을 돌려줄 수 있다. 각 단계 이름은 사이클 안에서 고유해야 하고 `start`와 `MD`는 공통 단계로 예약한다.

- `validate`는 입력과 MD 중의 기하 검사를 맡고, `audit`은 완화한 구조의 결합을 확인한다. `check_start`에서 첫 반응의 전제 조건을 확인한다.
- `propose`는 원본을 유지하고 새 구조와 반응 기록을 반환한다. 기록의 `sites_before`와 `events`가 반복 종료에 쓰인다. 반응 수 상한과 선택적인 자리 필터를 적용한다. `verify`는 단계 전후 원소 수지를 검사한다.
- `metrics`는 초기 구조, 사이클 시작 구조, 현재 구조와 단계별 사건을 받아 공정별 출력 열을 정의한다. 새 공정에는 전구체·리간드별 결합 판정과 부산물, 화학량론, 두께 환산 근거가 각각 필요하다. HfO₂ 적용 전에는 해당 계에 대한 별도 검증이 필요하다.

### 영역별 실험을 추가할 때

`Study.allow`는 후보가 반응을 시도하기 전에, `Study.observe`는 각 단계의 구조가 저장된 뒤 호출된다. 다음 예시는 extxyz에 직접 부여한 정수 배열 `blocked`를 읽는 연결 예시다. 배열이 없으면 기본 동작과 같다. 이 배열은 OH의 O 원자에 1을 표시하며, 실제 억제제 반응이나 선택성 예측은 포함하지 않는다.

```python
from ald_mlip.growth import parse, run
from ald_mlip.process import Study

class SiteStudy(Study):
    def allow(self, cycle, phase, atoms, ids):
        mask = atoms.arrays.get("blocked")
        if phase != "TMA" or mask is None:
            return True
        return all(mask[i] == 0 for i in ids)

    def observe(self, atoms, row, folder):
        (folder / "formula.txt").write_text(atoms.get_chemical_formula())

cfg = parse(["examples/Al2O3/multi_oh.xyz", "--geometry-only",
             "--out", "work/site_check"])
run(cfg, study=SiteStudy())
```

`allow`는 전달받은 구조를 수정하지 않아야 한다. `ids`는 패스 직전의 인덱스다. 두 자리 반응은 두 O를 한 번에 넘긴다. 원자 삭제로 인덱스가 바뀌므로 첫 프레임의 번호를 영구적인 영역 표지로 쓰지 않는다. `observe`는 독립적인 구조와 결과 행 사본을 받는다. 초기 자리 차단과 새로 생긴 막 위의 반응을 구분하고, 이동하는 원자와 고정된 공간 영역 중 어느 쪽을 추적할지 명시해야 한다. 자리 필터 자체로 억제제의 입체 구조나 탈착을 재현할 수는 없다.

[확장 테스트](tests/test_extensions.py)는 기본 계산의 재현성, 두 자리 필터, 단계별 관측과 공정 교체를 확인한다.

## 참고 문헌

- [Ab Initio Investigation of Surface Chemistry of Alumina ALD, J. Phys. Chem. C (2015)](https://doi.org/10.1021/acs.jpcc.5b02382) — MMA 중간체와 후속 리간드 교환
- [Bartram 외, J. Phys. Chem. 95, 4453 (1991)](https://doi.org/10.1021/j100164a054) — 실리카의 TMA 흡착과 Si–CH₃

- [Weckman & Laasonen, PCCP 17, 17322 (2015)](https://doi.org/10.1039/C5CP01912E) — 수산화 알루미나에서 TMA 교환과 물 반응 경로
- [Puurunen, Applied Surface Science 245, 6 (2005)](https://doi.org/10.1016/j.apsusc.2004.10.003) — OH 밀도, 메틸기 입체 차단과 성장량
- [SevenNet ASE 계산기](https://sevennet.readthedocs.io/en/stable/user_guide/ase_calculator.html)

거리 기준과 배치 확률, 탐색 횟수는 이 구현의 초기 설정이다. 문헌에서 해당 값들의 정량적 타당성을 검증한 것으로 해석하지 않는다.
