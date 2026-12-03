# 연구 보고서 — TMA의 Al₂O₃ 및 SiO₂ 표면 흡착과 1차 리간드 교환 반응

**문서 상태:** 초기 구조와 자동 계산 워크플로 제작 완료 / **실제 MLIP relaxation과 에너지 계산 미수행**

**작성일:** 2026-11-30 · **단위:** Å, eV, eV/Å

## 1. 목적

TMA(trimethylaluminum, Al(CH₃)₃)가 두 종류의 수산화 표면에 접근하는 초기
흡착 복합체와, 표면 –OH의 H가 한 methyl ligand에 이동해 CH₄가 발생하는
첫 번째 반응 전후 상태를 비교한다. 비교 가능한 모든 에너지를 동일한
사전학습 MLIP에서 계산하도록 자동화한다.

**실험으로 관측된 수치, DFT 최적화 구조, 반응 활성화 장벽을 제공하는
보고서가 아니다.** 예제 `.xyz`는 작업을 시작하기 위한 이상화된 3차원 좌표다.

## 2. 계산 모델 및 초기 가정

| 항목 | Al₂O₃ | SiO₂ |
|---|---|---|
| 결정 모델 | α-Al₂O₃ corundum (R-3c) | α-quartz (P3₁21) |
| 결정면 | (0001), hexagonal conventional cell | (001) |
| 실공간 lateral supercell | 2 × 2 | 2 × 2 |
| 초기 slab 두께 설정 | 최소 13 Å | 최소 13 Å |
| 초기 vacuum 설정 | 최소 20 Å | 최소 20 Å |
| 바닥 원자 | 최저 3.5 Å의 원자 고정 | 동일 |
| 반응 활성 사이트 | 최상단 Al에 terminal –OH 1개 추가 | 최상단 Si에 terminal –OH 1개 추가 |
| 기체 분자 | TMA 단량체, 비주기 | TMA 단량체, 비주기 |

슬랩의 다른 노출 사이트들은 완전한 수산화 처리/전하 중성화가 이루어지지
않았다. 따라서 실제 시료의 `γ-Al₂O₃`, 비정질 Al₂O₃, 비정질 SiO₂를
대표하지 않으며, 전자적 특성이나 실제 흡착에너지에 체계적 오차가 생길 수 있다.
**출판 가능한 물성 수치 계산에는 반드시 검증된 수산화 slab로 교체해야 한다.**

## 3. 반응 스토이키오메트리 및 구조 파일

```text
R0 = slab–OH + Al(CH3)3(g)
R1 = slab–OH···Al(CH3)3 (adsorption adduct)
R2 = slab–O–Al(CH3)2 + CH4(g)
```

`R0`와 `R2`는 Al, O, Si, C, H의 전체 개수가 정확히 같다.
R1은 R0와 같은 원자수를 한 셀에 배치한 구조이며, R2는 생성물
표면과 독립적으로 최적화한 CH₄ 기체 분자의 합으로 계산한다.

| 파일 | 내용 | 현재 상태 |
|---|---|---|
| `examples/Al2O3/surface_oh_initial.xyz` | single-OH α-Al₂O₃(0001) | 초기 추정 |
| `examples/SiO2/surface_oh_initial.xyz` | single-OH α-quartz(001) | 초기 추정 |
| `examples/gas/tma_initial.xyz` | TMA 단량체 | 초기 추정 |
| `examples/gas/ch4_initial.xyz` | CH₄ | 초기 추정 |
| `examples/*/tma_adduct_PREVIEW_unrelaxed.xyz` | TMA 접근 배향 시각화 | 초기 추정, 계산용 최종 입력 아님 |
| `examples/*/mma_product_PREVIEW_unrelaxed.xyz` | surface–O–Al(CH₃)₂ 반응 후 표면 | 초기 추정, 계산용 최종 입력 아님 |

`work/<model>/` 폴더에 후속 `.xyz`, 최적화 로그, 에너지 JSON이 생성된다.
`*.xyz`는 extended XYZ이므로 cell, PBC, 하부 고정 정보가 포함된다.

## 4. 실행 순서 및 에너지 식

1. 구조를 생성하고 VESTA/OVITO/ASE로 원자 간 거리를 검사한다.
2. 동일 MLIP로 **TMA(g)**, **CH₄(g)**, **Al₂O₃–OH**, **SiO₂–OH**를 각각 최적화한다.
3. 최적화된 slab와 TMA를 조립하여 각 표면의 `R1` 초기 배향을 만든다.
4. 최적화된 slab에서 OH의 H를 제거하고 `surface–O–Al(CH₃)₂`를 만들어 `R2` 표면을 준비한다.
5. R1과 R2 표면을 따로 최적화하고, 모든 계산 수렴 여부를 확인한다.
6. 다음 식으로 0 K 퍼텐셜에너지 차이를 계산한다.

\[
E_{\mathrm{ads}}=E_{R1}-E_{\mathrm{slab-OH}}-E_{\mathrm{TMA(g)}}
\]

\[
\Delta E_{\mathrm{ligand}}=E_{\mathrm{R2,surface}}+E_{\mathrm{CH_4(g)}}-E_{R1}
\]

\[
\Delta E_{\mathrm{overall}}=E_{\mathrm{R2,surface}}+E_{\mathrm{CH_4(g)}}
-E_{\mathrm{slab-OH}}-E_{\mathrm{TMA(g)}}
\]

**식 검증:** `ΔEoverall = Eads + ΔEligand` (수치상 0에 가까운 잔차).

주의: 위 식은 **반응 에너지**이며 **반응 장벽(Ea)**, 반응속도,
흡착 자유에너지(ΔG), 유한온도 효과를 의미하지 않는다.

## 5. 결과 기록표 — 계산 전 상태

| 측정량 | Al₂O₃(0001) | SiO₂(001) |
|---|---|---|
| E(surface–OH), eV | 미계산 | 미계산 |
| E(TMA gas), eV | 공통 · 미계산 | 공통 · 미계산 |
| E(CH₄ gas), eV | 공통 · 미계산 | 공통 · 미계산 |
| E(adsorption adduct), eV | 미계산 | 미계산 |
| E(surface–O–Al(CH₃)₂), eV | 미계산 | 미계산 |
| Eads, eV | 미계산 | 미계산 |
| ΔEligand, eV | 미계산 | 미계산 |
| ΔEoverall, eV | 미계산 | 미계산 |

수렴 완료 후 `tma-ald analyze`가 수치 결과를
`work/<model>/reaction_energies.json`에 기록한다. 수치가 없는 상태에서
임의의 흡착에너지/반응에너지를 채워 넣지 않는다.

## 6. 신뢰도 확보를 위한 추가 작업

- **표면:** 표면 수산기 농도(OH/nm²), 재구성, bottom termination, dipole,
  vacuum·slab·lateral-size 수렴 검사를 수행한다. 여러 OH site를 시험한다.
- **모델 범위:** Al–O–C–H–Si 혼합 결합과 해리/형성 영역은 MLIP 학습
  분포 밖일 수 있다. 특히 proton transfer와 분산·전하 이동의 DFT 교차 검증 필요.
- **표면의 현실성:** 공정상 SiO₂/Al₂O₃는 비정질/수산화된 경우가 많다.
  여기의 α 결정면은 코드 재현성 검증용이며 실제 ALD surface가 아니다.
- **모델 일관성:** gas/slab/adduct/product를 동일 모델, 동일 모드로
  계산한다. MP·OMat 등 DFT 기준/원소별 기준 에너지 보정 방식도 확인한다.
- **반응경로:** 활성화 장벽이 필요하면 최적화된 R1/R2를 바탕으로
  NEB/CI-NEB를 수행하고 transition state를 진동수로 확인한다.
- **후속 H₂O 단계:** 표면 methyl의 hydrolysis는 별도 반응이므로
  H₂O(g) 참조와 2차 생성물을 새로 정의해야 한다.

## 7. 근거 문헌·기술 출처

1. α-Al₂O₃ 결정 구조: [COD / corundum](https://solsa.crystallography.net/rod/8100050.html)
2. α-quartz 결정 좌표: [Kihara et al. 구조 분석 종합](https://doi.org/10.1524/zkri.2009.1219)
3. TMA + hydroxylated γ-Al₂O₃ ALD 반응:
   [J. Phys. Chem. C 2015](https://doi.org/10.1021/acs.jpcc.5b02382)
4. 수산화 표면에서 TMA → methane 탈리:
   [Surface Science 2024](https://www.sciencedirect.com/science/article/pii/S0039602824001316)
5. 표면 표현의 한계(α-quartz vs 현실 표면):
   [JVST A 2026](https://doi.org/10.1116/6.0004954)
6. 계산 패키지: [ASE](https://ase.gitlab.io/ase/),
   [MACE](https://github.com/ACEsuit/mace),
   [SevenNet](https://github.com/MDIL-SNU/SevenNet),
   [ORB](https://github.com/orbital-materials/orb-models)

