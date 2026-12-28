# 두 기판에서 TMA 포화부터 600 K 열처리까지

**목적**은 첫 사이클에서 어느 흡착, 치환, 완화 단계부터 구조가 달라지는지 찾는 것이다. `tma-step`은 반응 생성물을 규칙으로 만들고 SevenNet으로 힘을 구한다. TMA 입사 과정, 반응 장벽, 실제 노출량은 계산하지 않는다. 이 문서는 실행 전 설계이며 계산 결과는 포함하지 않는다.

## 3 nm 기본 실행 순서

현재 두 기판에서는 **A 순차 흡착**을 기본으로 사용한다. `cells → saturate → water → anneal` 순서이며 별도의 단일 TMA 검증이나 동시 흡착 비교는 실행하지 않는다.

[셀 준비와 설치 방법](START_3NM_ko.md)을 따라 SevenNet이 있는 환경의 저장소에서 `python -m pip install -e .`를 실행한다. 아래 명령은 `tma-ald-mlip` 디렉터리 기준이다. 각 단계가 끝날 때 해당 파일을 검토하고 다음 명령을 실행한다. 자동으로 다음 단계에 진입하지 않는다.

```bash
export MODEL=/path/to/checkpoint.pth
export DEVICE=cuda
export ROOT=work/paired
# 필요한 경우에만 체크포인트에 맞춰 MODAL도 지정한다.
bash scripts/paired_steps.sh cells
```

초기 셀은 결정질 Al₂O₃와 SiO₂, 면적 9 nm², 해리된 물 23개, 목표 OH 46개다. `cells/<기판>/cell.json`에서 실제 OH와 면내 변형률을 확인한다. 정사각형 변형을 피하려면 첫 명령 대신 `tma-start --material both --until build --geometry-only --native --out "$ROOT/cells"`를 사용한다.

### 1. TMA 순차 흡착부터 포화까지

```bash
bash scripts/paired_steps.sh saturate
```

처음에만 기판을 하부 고정 조건으로 완화한다. `saturate`는 각 기판의 `cells/<기판>/surface.xyz`에서 바로 시작한다. 한 분자씩 붙이고 매번 국부 완화하며 포화까지 자동으로 진행한다. 아래 방식으로 TMA 배치와 첫 교환 생성물의 공간을 확인한다. 단일 분자의 흡착 에너지를 조사하는 별도 명령 `tma-start --until adsorb`에는 적용되지 않는다.

1. 고정되지 않은 OH를 무작위 순서로 방문한다. 실험실 좌표의 +z 방향이나 상부가 열려 있는지는 요구하지 않는다. 초기 셀 보고서의 수직 노출 OH 수는 기판 진단용이다.
2. 해당 O에 결합한 Al·Si와 H에서 멀어지는 쪽부터 구면 전체로 방향을 분산하고 각 방향에서 분자도 회전한다. TMA 13개 원자의 충돌을 먼저 검사한다. O와 TMA 중심 Al의 초기 거리는 2.65 Å이며 OH의 H가 아직 남아 있다.
3. 통과한 방향에서만 H를 제외하고 O–Al 거리 1.82 Å인 DMA 생성물의 겹침을 검사한다. 둘 다 통과하면 즉시 탐색을 끝내고 그 한 건만 국부 완화한다. 두 구조는 독립적으로 만든 반응 전후의 기하학적 가정이다. 기체 경로와 전이상태를 보장하지 않는다. 밀폐된 빈 공간이나 하부의 고정되지 않은 OH도 선택될 수 있다.
4. 자세 탐색에는 SevenNet을 호출하지 않는다. 주기 경계를 반영한 3차원 공간 인덱스에서 한 OH 주변 이웃을 찾아 모든 회전에 재사용한다. 검색 반경은 두 분자 구조의 최대 도달 거리와 충돌 기준의 합으로 정한다. 좌표가 바뀌면 이전 인덱스와 캐시를 폐기한다.

`event.json`과 `empty_*.json`에는 방문한 자리 수(`sites_checked`), TMA·DMA 자세 검사 수(`tma_trials`, `dma_trials`), 단계별로 차단된 자리 수(`tma_blocked`, `dma_blocked`)가 남는다. 채택한 TMA의 13개 좌표와 회전행렬도 이벤트에 저장한다. `events.csv`의 `OH_unlocked`는 기하학 검사 **전**의 고정되지 않은 OH 수다. 두 기판 스크립트에서는 환경변수 `TRIALS`로 OH별 최대 자세 수를 바꾼다. 기본값은 24다.

#### 국부 완화 범위

- 기본 `REGION=crop`은 새 Al 중심 반경 5 Å의 원자만 움직인다. 5–12 Å 구간은 고정 완충층이다. 12 Å 밖의 원자는 SevenNet 입력에서 제외한다. 원래 xy 주기 경계와 하부 고정층은 유지한다.
- `REGION=full`은 같은 반경 5 Å만 움직인다. 이때 SevenNet에는 전체 셀을 넣는다. 두 모드 모두 완화 도중 선택한 원자 목록은 고정된다.
- 두 방식 모두 포화 실행 중 첫 국부 완화 직전과 직후에 각각 같은 좌표에서 전체 셀과 국부 셀의 힘을 비교한다. `saturate/<기판>/first_force_check.json`의 `before`, `after`에서 활성 원자의 최대 차이, RMS 차이, 중심 Al 차이와 원자별 힘 벡터를 본다. 단위는 eV/Å다. 완화 경로는 선택한 모드 하나만 실행한다.
- 최대 벡터 차이가 완화 기준 0.05 eV/Å를 넘으면 경고한다. 이 기준은 진단용이며 오차 보증이 아니다. 버퍼 7 Å는 시작값이다. 모델의 메시지 전달 범위에 따라 바깥 원자의 영향이 남을 수 있다. 차이가 크면 완충층을 넓히거나 같은 초기 셀로 `full`을 사용해 **첫 DMA부터** 다시 만든다. 잘린 영역의 총에너지로 다른 흡착 자리의 안정성을 비교하지 않는다.

기존 결과를 보존하면서 Al₂O₃만 다시 비교하는 예시다.

```bash
tma-step saturate "$ROOT/cells/Al2O3/surface.xyz" --region full \
  --model "$MODEL" --device "$DEVICE" --out work/reference_Al2O3
```

#### 포화 판정

1. M–OH + Al(CH₃)₃ → M–O–Al(CH₃)₂ + CH₄. DMA 한 개를 만든 뒤 국부 완화한다.
2. 이미 붙은 DMA에서 인접 OH와의 두 번째 교환이 가능하면 한 건씩 MMA와 CH₄를 만들고 같은 방식으로 다시 완화한다. 새 TMA를 소모하지 않는다. 처음부터 OH 두 개에 MMA를 넣는 경로는 끈다.
3. 완화된 구조에서 인접 OH, 남은 메틸과 고정되지 않은 OH를 다시 찾는다. CH₃가 두 Al에 걸친 경우에는 가까운 Al에 한 번 배정하고 별도 집계한다.
4. 후속 교환과 새 DMA 배치가 모두 실패한 전체 탐색이 연속 3회이면 기하학적 포화로 기록한다. OH당 최대 24개 자세를 검사한다. 무한 반복 방지용 상한은 256과 (초기 OH 수 × 2 + 2) 중 큰 값이다. `MAX_EVENTS`로 별도 지정할 수 있다. 첫 DMA조차 들어가지 않거나 상한에 걸리면 실패로 종료한다.

`events.csv`는 반응 직후의 DMA, MMA, 메틸 브리지, OH, 누적 증착 Al/nm²를 담는다. `stop.json`에는 이번 사이클의 TMA와 CH₄ 수가 있다. 각 반응의 `event.json`, `initial.xyz`, `final.xyz`, `region.json`으로 원자 번호를 추적한다. 이 방식은 무작위 순서와 충돌 기준에 의존한다. 여러 seed에서 반복해야 순서 민감도를 추정할 수 있다.

### 2A. 전체 가수분해와 완화 한 번

```bash
bash scripts/paired_steps.sh water
```

모든 Al–CH₃를 Al–OH로 동시에 바꾼다. DMA당 H₂O 2개, MMA당 1개를 소비하며 치환마다 CH₄ 1개를 방출한다고 가정한다. 기체는 원소 수지에만 포함한다. 물의 접근성 제한은 적용하지 않는다. OH 방향을 바꿔도 충돌을 피하지 못하거나 미배정 C가 있으면 중단한다. 모든 치환 후 기존 하부 고정층을 제외한 셀 전체를 한 번 완화한다. `water.json`에서 두 반쪽 반응의 CH₄ 총합이 투입 TMA 수의 3배인지 확인한다.

### 2B. 승온, 유지, 최종 완화

```bash
bash scripts/paired_steps.sh anneal
```

Langevin MD로 300→600 K를 1 ps에 걸쳐 승온하고 600 K에서 1 ps 유지한다. 시간 간격은 0.25 fs이며 총 8,000스텝이다. 하부 고정층 외에는 전부 움직인다. `temperature.csv`에서 목표 온도와 실제 온도를 비교한다. `md.xyz`는 온도 변화 중 좌표, `hot.xyz`는 MD 종료 좌표, `final.xyz`는 마지막 FIRE 에너지 최소화 후 구조다. 최종 완화는 별도의 냉각 MD를 포함하지 않는다.

## 막 형성 검토

`network_before.json`, `network_hot.json`, `network.json`에서 순서대로 열처리 전, 고온 종료, 최종 완화 구조를 비교한다.

- `ald_Al`로 도입 사이클을 표시한 Al만 중심으로 센다. Al–O 거리 2.35 Å 이내의 기판 O도 배위수에 포함한다.
- 증착 Al끼리 O를 공유하면 연결한다. `shared_O`, `largest_fraction`, 각 클러스터의 `wrap_xy`를 본다. 셀 경계를 한 번 넘는 결합만으로 연결막이라고 판정하지 않는다. 주기 방향을 감는 닫힌 경로가 있는지 검사한다.
- Al–O 거리 목록, 배위수 분포, 증착 Al 높이를 함께 본다. 한 사이클과 2 ps MD로 비정질 여부나 정상 성장률을 판정할 수 없다. 물 단계에서 탄소를 모두 제거하도록 가정했으므로 잔류 C=0은 실험적 예측이 아니다. 강제 축합이나 물 탈착은 넣지 않았다. H와 OH 누적도 함께 점검한다.

다음 사이클은 `tma-step saturate "$ROOT/anneal/Al2O3/final.xyz" --model "$MODEL" --device "$DEVICE" --out work/cycle2_saturate`처럼 시작할 수 있다. 원자별 태그와 고정 조건이 포함된 ASE extended XYZ를 유지한다. `--modal`이 필요한 모델은 개별 명령에도 동일하게 지정한다. 두 기판 스크립트는 완료된 결과를 건너뛰므로 설정을 바꿔 처음부터 비교할 때는 새 ROOT를 사용한다.


## 선택 기능 · 큰 셀에서 A와 B 비교하기

기본 3 nm 실행에는 이 절의 명령이 필요 없다. 비교용으로 새 ROOT에서 셀을 준비하거나 기존 초기 셀을 그대로 사용한다.

```bash
bash scripts/paired_steps.sh compare
```

기판마다 같은 초기 구조를 한 번 완화하고 두 복사본에 동일한 모델, 시드, 방향 탐색 수, 포화 판정 조건을 적용한다. 첫 반응 이후의 후보 순서와 구조는 서로 달라질 수 있다.

| 항목 | A · sequential | B · batch |
|---|---|---|
| 한 번의 완화 | TMA 1개 | 거리 조건을 만족하는 만큼 배치 |
| 위치 선정 | 무작위 OH, 첫 유효 자세 | 같은 순서로 확인하며 가능한 자리 추가 |
| DMA → MMA | 국부 완화 후 한 건씩 | 공동 완화 후 한 건씩 |
| 다음 탐색 | 완화 후 전체 후보 갱신 | 거리로 보류한 자리까지 다시 탐색 |

B는 개수 제한이 없는 `--batch-size 0`을 기본값으로 쓴다. 한 번의 무작위 순회에서 넣을 수 있는 만큼만 묶는다. 전역 최대 배치량은 보장하지 않는다. 움직이는 두 구가 겹치지 않도록 완화 전 Al 중심 간 주기 최단 거리를 기본 10 Å보다 크게 유지하며, 분자 크기에 따라 더 멀리 잡을 수 있다. 가까운 자리는 다음 회차로 보류한다. 고정 완충층은 겹쳐도 한 번만 포함한다. 여러 영역을 합쳐 **공동 FIRE 완화 한 번**을 수행하므로 여러 GPU에 독립 작업을 분배하는 방식과 다르다. 멀리 떨어져 있어도 상호작용이 남을 수 있다.

`$ROOT/compare/<기판>/comparison.csv`에서 `TMA_cycle`, `Al_nm2`, `DMA`, `MMA`, `OH`와 함께 실제 최대 묶음 크기(`largest_batch`), 여러 개가 붙은 묶음 수(`multi_TMA_groups`), 국부 완화 횟수(`local_relaxations`), FIRE 스텝 수와 포화 시간(`saturation_seconds`)을 비교한다. 시간에는 공통 초기 기판 완화가 빠지며 파일 저장과 첫 힘 비교가 포함된다. B의 계산 원자 수가 커지면 완화 횟수가 줄어도 더 느릴 수 있다. 우열은 여러 시드에서 다시 확인한다.

비교 결과에서 한 경로만 후속 처리하려면 아래 예시의 `batch`를 선택하거나 `sequential`로 바꾼다.

```bash
METHOD=batch bash scripts/paired_steps.sh water
METHOD=batch bash scripts/paired_steps.sh anneal
```

B만 실행할 경우 새 ROOT에서 셀을 만든 뒤 `BATCH_SIZE=0 bash scripts/paired_steps.sh saturate`를 사용한다. 양의 정수를 지정하면 그 개수까지만 넣는다. 별도 설정이 없는 `saturate`는 항상 A다. `tma-step first`는 기존 체크포인트 호환을 위해 남겨 두었다.
