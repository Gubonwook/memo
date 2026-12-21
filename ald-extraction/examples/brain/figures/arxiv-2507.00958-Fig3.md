---
title: "Fig. 3 · Development of an Atomic Layer Deposition System for Deposition of Alumina as a Hydrogen Permeation Barrier"
description: "Film Thickness vs ALD Cycles (100°C (offset +10nm), 160°C (offset +5nm), 210°C) — Development of an Atomic Layer Deposition System for Deposition of Alumina as a Hydrogen Permeation Barrier"
tags: ["ALD", "figure", "Al2O3"]
paper: "[[arxiv-2507.00958]]"
review_status: ai_checked
flags: ["caption_legend_conflict"]
type: figure
---

Fig. 3 (scatter + linear fit). x: ALD Cycles [cycle], y: Film Thickness [nm].
- 100°C (offset +10nm), 100 °C (그림에서 10 띄운 값을 뺀 결과): (50, 5.14); (100, 10.45); (150, 15.24); (200, 22.5)
- 160°C (offset +5nm), 160 °C (그림에서 5 띄운 값을 뺀 결과): (50, 4.93); (100, 10.58); (150, 16.95); (200, 24.04)
- 210°C, 210 °C: (50, 4.9); (100, 10.99); (150, 16.37); (200, 21.95)
경향: 세 온도 모두 50~200 cycles에서 두께가 거의 직선으로 늘어난다. 분홍색 선은 맞춤선이며 점이 아니다.
계산값(논문 주장 아님) 100°C (offset +10nm): growth_per_cycle = 0.11374 nm/cycle (linear fit, n=4, R2=0.9914, y_offset 10 제거)
계산값(논문 주장 아님) 100°C (offset +10nm): y_intercept = -0.885 nm (linear fit, n=4, R2=0.9914, y_offset 10 제거)
계산값(논문 주장 아님) 100°C (offset +10nm): x_intercept = 7.8 cycle (linear fit, n=4, R2=0.9914, y_offset 10 제거)
계산값(논문 주장 아님) 160°C (offset +5nm): growth_per_cycle = 0.1274 nm/cycle (linear fit, n=4, R2=0.9975, y_offset 5 제거)
계산값(논문 주장 아님) 160°C (offset +5nm): y_intercept = -1.8 nm (linear fit, n=4, R2=0.9975, y_offset 5 제거)
계산값(논문 주장 아님) 160°C (offset +5nm): x_intercept = 14.1 cycle (linear fit, n=4, R2=0.9975, y_offset 5 제거)
계산값(논문 주장 아님) 210°C: growth_per_cycle = 0.11306 nm/cycle (linear fit, n=4, R2=0.9993)
계산값(논문 주장 아님) 210°C: y_intercept = -0.58 nm (linear fit, n=4, R2=0.9993)
계산값(논문 주장 아님) 210°C: x_intercept = 5.1 cycle (linear fit, n=4, R2=0.9993)
본문 Sec. III.1: 50, 100, 150, 200 cycles로 온도별 성장 속도를 재고 직선으로 맞췄다. 그림은 보기 좋게 오프셋을 주었다고 밝힌다. 본문은 네 온도라고 쓰지만 그림과 표에는 세 온도만 있다.
본문 Table 2: 직선 맞춤에서 얻은 GPC와 y절편을 온도별로 정리했다.
  · 본문 1.14 Å/cycle ↔ 그림 1.137 (fit:100°C (offset +10nm)): 일치
  · 본문 -9 Å ↔ 그림 -8.8 (y_intercept:100°C (offset +10nm)): 일치
  · 본문 1.27 Å/cycle ↔ 그림 1.274 (fit:160°C (offset +5nm)): 일치
  · 본문 -18 Å ↔ 그림 -18 (y_intercept:160°C (offset +5nm)): 일치
  · 본문 1.13 Å/cycle ↔ 그림 1.131 (fit:210°C): 일치
  · 본문 -5.6 Å ↔ 그림 -5.8 (y_intercept:210°C): 일치
주의: 캡션은 160°C +5 nm, 210°C +10 nm라고 하고 범례는 100°C +10 nm, 160°C +5 nm라고 한다. 범례대로 빼면 Table 2의 y절편과 맞으므로 범례를 따랐다.

논문: [[arxiv-2507.00958]]
