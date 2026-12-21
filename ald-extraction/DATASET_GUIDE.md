# ALD 논문 데이터셋 만들기: 다른 LLM이 따라 하는 작업 지침

2026-12-21 · 이 문서는 **어떤 LLM이든 읽고 같은 형식의 데이터셋을 만들 수 있게** 쓴 지침입니다.
코드 설치와 연결은 [build-guide.md](build-guide.md), 완성 예시는 [examples/](examples/), 모델 튜닝은 [QWEN4_TUNING.md](QWEN4_TUNING.md)를 봅니다.

---

## 0. 이 문서를 읽는 LLM에게 (규칙)

1. **논문에 없는 값을 만들지 않는다.** 없으면 `null` 또는 `""`로 둔다.
2. **근거 없는 값은 저장하지 않는다.** 모든 값에 쪽·절·표·그림 번호를 붙인다.
3. **언급이 없는 것과 "증착 안 됨"은 다르다.** 언급이 없으면 `""`, 안 됐다고 쓰여 있을 때만 `none`이다.
4. **단위를 바꾸지 않는다.** 논문에 적힌 대로 쓰고, 변환은 코드(`norm_value`)에 맡긴다.
5. **이상한 값을 고치지 않는다.** `issues`에 적고 사람에게 넘긴다.
6. **그림에서 읽은 값, 계산한 값, 논문이 말한 값을 섞지 않는다.** 각각 `figures[].series`, `figures[].derived`, `processes[].measurements`에 들어간다.
7. `review_status`를 스스로 `human_verified`로 바꾸지 않는다. 사람만 바꾼다.

---

## 1. 전체 구조

```
PDF
 ├─ ① 본문·표 추출 ──────────────→ processes[].measurements
 ├─ ② 그래프 읽기 (사진은 제외) ──→ figures[].series
 ├─ ③ 그림 ↔ 본문 연결, 값 대조 ─→ figures[].links, derived
 ├─ ④ 자동 검증 → 사람 확인 ─────→ flags, issues, review_status
 └─ records/<논문>.json   ← 원본은 이것 하나
        ├→ 듀얼 브레인: 마크다운 노트 + index.md + chunks.jsonl
        └→ 학습용: chat.*.jsonl (LLM), decision.*.jsonl (판정 모델)
```

**고칠 때는 항상 `records/`의 JSON을 고치고 나머지는 다시 만든다.** 노트나 학습 파일을 직접 고치지 않는다.

---

## 2. 기록 형식

논문 1편 = `PaperRecord` 1개. 전체 정의는 [examples/schema.json](examples/schema.json), 코드는 `code/ald_extract/schema.py`입니다.

**조건이 하나라도 다르면 `Process`를 나눈다.** 기판, 온도, 억제제, 사이클 수, 펄스 시간이 다르면 다른 실험입니다.

```json
{
  "label": "T160",
  "material": "Al2O3",
  "precursors": [{"name": "TMA", "smiles": "C[Al](C)C"}],
  "coreactants": [{"name": "H2O", "smiles": "O", "plasma": false}],
  "substrate": "Si (native oxide)",
  "surface_treatment": "",
  "deposition_temp_c": 160.0,
  "growth_outcome": "growth",
  "measurements": [{
    "name": "growth_per_cycle", "value": 1.27, "unit": "Å/cycle",
    "method_of_measurement": "ellipsometry",
    "source": {"method": "table", "ref": "Table 2", "quote": "", "summary": "기울기"}
  }]
}
```

### 성장 결과

| 값 | 뜻 |
|---|---|
| `growth` | 그 조건에서 성장 |
| `delayed` | 핵생성 지연 후 성장. 지연 cycle은 `nucleation_delay`로 따로 저장 |
| `partial` | 일부 입자만 생기거나, 성장 영역보다 적게 증착 |
| `none` | **보고된 cycle까지** 증착 없음. `cycles`를 반드시 함께 저장 |
| `""` | 논문에 언급 없음 |

흡착은 `adsorption_outcome`에 `yes / partial / no`로 따로 적는다.

### 측정 이름 (이 이름을 그대로 쓴다)

`growth_per_cycle`, `thickness`, `nucleation_delay`, `selectivity`, `resistivity`, `roughness`, `density`, `y_intercept`. 없는 항목은 영어 snake_case로 새로 만들고, 처음 쓸 때 사람에게 알린다.

- 범위로 적힌 값("8–12")은 낮은 값을 `value`에, 원문 표기를 `condition`에 둔다.
- 부등호 값(">0.9")은 숫자를 `value`에, "하한값 (>)"을 `condition`에 둔다.

### SMILES

- 분자(전구체, 반응물, 억제제)에만 쓴다. **기판과 박막은 쓰지 않는다.** `"SiO2, -OH terminated"`처럼 표면 상태까지 글로 적는다.
- 금속 착물은 리간드를 떼어 이온으로 적는 방식으로 통일했다. 예: Ru(EtCp)2 → `CC[c-]1cccc1.CC[c-]1cccc1.[Ru+2]`. 결합 정보가 사라지는 표기이므로 구조 계산에 쓰지 않는다.
- 약어의 정식 명칭을 모르면 비워 둔다. RDKit으로 읽히는지 확인한다.

---

## 3. 그래프 읽기

### 3-1. 대상 고르기

| 종류 | `kind` | 처리 |
|---|---|---|
| 숫자 축이 있는 그래프 (GPC, 두께, 선택비, XRD, XPS, FTIR 등) | `data` | 아래 순서로 읽는다. 스펙트럼은 봉우리만 |
| SEM, TEM, AFM 사진 | `image` | 수치화하지 않는다. 사진 옆에 숫자가 적혀 있으면 본문 추출에서 다룬다 |
| 장치 그림, 반응 모식도 | `schematic` | 수치화하지 않는다 |

### 3-2. 읽는 순서

1. **패널 나누기.** (a), (b)는 별개 그림이다. y축이 두 개면 `a-left`, `a-right`로 나눈다.
2. **축.** 이름, 단위, 눈금 범위, 로그 여부를 먼저 적는다. 점은 그다음이다.
3. **범례.** 색과 모양을 조건(온도, 기판)에 연결한다.
4. **오프셋 확인.** 보기 좋게 띄운 그래프인지 범례와 캡션을 **둘 다** 본다. 있으면 `y_offset`에 적고, 점은 보이는 값 그대로 둔다.
5. **점 읽기.** 실제 측정점만 읽는다. 맞춤선과 눈안내선은 점이 아니다.
6. **경향.** 보이는 것만 `trend`에 1~2문장. 원인은 쓰지 않는다.
7. **못 읽은 것.** 겹친 점, 잘린 축, 흐린 범례를 `unreadable`에 적는다.

### 3-3. 읽는 도구 고르기

| 상황 | 방법 | `reading_method` |
|---|---|---|
| 계열마다 색이 다른 점 그래프 | 축과 색은 LLM이나 사람이 정하고, 좌표는 `digitize.py`가 계산 | `pixel` |
| 그 밖의 그래프 | 비전 모델로 3회 이상 읽고 중앙값 | `vlm` |
| 흑백이거나 많이 겹침 | WebPlotDigitizer 등으로 사람이 | `manual` |

`digitize.py`는 GPU와 외부 API 없이 돕니다.

```python
from PIL import Image
from ald_extract.digitize import Axis, digitize
img = Image.open("fig3.png")
x = Axis(126, 0, 611, 200)       # 픽셀 126 = 0 cycle, 픽셀 611 = 200 cycles
y = Axis(553, 0, 188, 25)        # 픽셀 553 = 0 nm,    픽셀 188 = 25 nm
pts = digitize(img, x, y, (31, 119, 180), exclude=[(110, 60, 390, 175)])   # exclude = 범례 상자
```

### 3-4. 읽은 뒤 자동 점검

| 플래그 | 뜻 |
|---|---|
| `outside_x_axis`, `outside_y_axis` | 점이 축 범위 밖. 축을 잘못 읽었을 가능성이 큼 |
| `high_variance` | 반복해서 읽은 값의 차이가 10% 초과 |
| `point_not_in_all_runs:계열` | 일부 실행에서만 나온 점. 없는 점일 수 있음 |
| `has_unreadable` | 못 읽은 부분이 있음 |
| `fit_not_linear:계열` | 두께-사이클 직선 맞춤 R² < 0.98. 지연이나 CVD성 성장일 수 있음 |
| `text_value_check` | 본문 숫자와 7% 넘게 다름. **틀렸다는 뜻이 아니라 사람이 볼 것** |
| `no_text_link` | 본문에서 이 그림을 언급한 문장을 못 찾음 |

---

## 4. 그림과 본문 연결

`link.py`가 LLM 없이 규칙으로 처리합니다.

1. "Fig. 3b", "Figs. 1a,b and 2"를 언급한 문장을 찾아 해당 패널의 `links`에 넣는다. 앞뒤 문장도 함께 저장한다.
2. x축이 사이클, y축이 두께면 직선을 맞춰 **GPC, y절편, x절편(지연 추정치)** 을 `derived`에 넣는다.
3. 그 문장의 숫자를 그림 값·계산값과 비교해 `agrees` 또는 `check`를 붙인다. nm와 Å는 자동으로 맞춘다.

규칙이 못 하는 것은 LLM이 보탭니다.

- 그림 번호 없이 "위 결과처럼"이라고 쓴 문장 연결
- 한 문장에 숫자가 여럿일 때 어느 계열의 값인지 구분 (코드는 가장 가까운 값과 비교하므로 **다른 계열과 우연히 맞을 수 있음**)
- 캡션, 범례, 본문이 서로 다른지 확인해 `issues`에 기록

### 실제 예시: arXiv 2507.00958, Fig. 3

[기록](examples/records/arxiv-2507.00958.json) · [노트](examples/brain/figures/arxiv-2507.00958-Fig3.md)

TMA/H2O로 만든 Al2O3의 두께-사이클 그래프입니다. 색으로 점을 읽고 오프셋을 뺀 뒤 직선을 맞춰 논문의 Table 2와 비교했습니다.

| 온도 | GPC: 그림에서 계산 | GPC: Table 2 | y절편: 그림 | y절편: Table 2 |
|---|---|---|---|---|
| 100 °C | 1.137 Å | 1.14 ± 0.07 | −8.8 Å | −9 ± 10 |
| 160 °C | 1.274 Å | 1.27 ± 0.05 | −18.0 Å | −18 ± 6 |
| 210 °C | 1.131 Å | 1.13 ± 0.02 | −5.8 Å | −5.6 ± 0.3 |

**여기서 배울 점:** 캡션은 "160 °C +5 nm, 210 °C +10 nm"라고 하고, 범례는 "100 °C +10 nm, 160 °C +5 nm"라고 합니다. 캡션만 믿었다면 100 °C 두께는 10 nm 크게, 210 °C 두께는 10 nm 작게 저장됐을 것입니다. 범례대로 빼야 Table 2의 절편과 맞습니다. **그림을 본문·표와 연결해야 이런 오류가 잡힙니다.**

이 예시는 점이 또렷하고 색이 나뉜 쉬운 그림 1개입니다. 다른 그림에서도 이만큼 맞는다는 근거는 아닙니다.

---

## 5. 내보내기

```bash
cd code && pip install -e ".[dev]" && pytest -q
export ALD_DATA_DIR=../examples              # records/ 가 들어 있는 폴더

ald-extract export-notes  ./brain            # 듀얼 브레인 노트
ald-extract export-chunks ./chunks.jsonl     # 검색 조각
ald-extract export-train  ./train            # 학습용 (human_verified만)
ald-extract schema        ./schema.json
```

공개 저장소에 올릴 때는 `--redact`를 붙입니다. 원문 문장과 캡션이 빠지고 요약과 위치만 남습니다.

### 5-1. 듀얼 브레인용

- `index.md`: 노트마다 한 줄. **검색 전에 이것부터 읽는다.**
- `papers/*.md`: 논문별 조건과 결과. `aliases`에 전구체 이름과 SMILES가 들어간다.
- `figures/*.md`: 그림별 점 값, 경향, 계산값, 연결된 본문. 논문 노트와 `[[링크]]`로 이어진다.
- `chunks.jsonl`: 실험 1건 또는 그림 1개가 조각 하나. 조각만 읽어도 논문과 조건을 알 수 있다.

**답변 LLM에게 줄 지시:** "조각에 있는 값만 쓴다. `계산값`은 논문이 말한 값이 아니라고 밝힌다. `확인 필요`와 `review_status`를 숨기지 않는다. 없으면 없다고 답한다."

### 5-2. LLM·판정 모델 학습용

| 파일 | 내용 | 용도 |
|---|---|---|
| `chat.*.jsonl` `extract` | 근거 문장 → 값 JSON | 추출 모델 |
| `chat.*.jsonl` `figure_value` | 그림 정보 → 특정 점의 값 | 그림 질의응답 |
| `chat.*.jsonl` `text_figure_match` | 본문 값이 그림과 맞나 (맞는 예 + 값을 바꾼 틀린 예) | 검증 모델 |
| `decision.*.jsonl` | 조건 → 성장/지연/부분/없음 | 판정 모델, 분류기 |
| `decision_chat.*.jsonl` | 위와 같은 문제를 대화 형식으로 | LLM LoRA ([QWEN4_TUNING.md](QWEN4_TUNING.md)) |

지키는 원칙:

- 기본은 `human_verified` 기록만 쓴다. `--allow-unverified`는 형식 확인용이다.
- **전구체를 공유하는 논문은 한 묶음으로** train/val/test를 나눈다. 묶음이 10개 미만이면 모두 train에 두고, 전구체를 하나씩 빼는 방식(LOPO)으로 평가한다.
- 조건이 같은데 라벨이 다르면 그 행을 모두 뺀다. 원인은 `records/`에서 찾는다.
- 값을 바꿔 만든 틀린 예는 `synthetic: true`로 표시한다.
- 각 행의 `license`를 확인한다. 논문 전문을 학습에 쓸 수 있는지는 라이선스마다 다르다.

---

## 6. 논문 1편 작업 순서 (체크리스트)

- [ ] 제목, DOI, 연도, 라이선스 기록
- [ ] 조건별로 `Process` 나누기. 비성장 기판도 반드시 포함
- [ ] 본문과 표의 값 추출, 값마다 위치 기록
- [ ] 그래프 패널마다 축 → 범례 → 오프셋 → 점 순서로 읽기
- [ ] 연결·대조 실행, `check` 항목 확인
- [ ] 두께 ÷ 사이클이 GPC와 대체로 맞는지 확인 (지연이 있으면 다를 수 있음)
- [ ] 캡션·본문·표·결론의 값이 서로 다른지 확인, 다르면 `issues`
- [ ] `ald-extract review`의 항목을 사람에게 전달

## 7. 지금 예시 데이터의 상태

`examples/records/`에는 논문 8편, 실험 108건이 있습니다.

- **사람이 확인한 기록은 0건입니다.** 모두 `ai_checked`이며 학습에 바로 쓰면 안 됩니다.
- `read_once` 플래그가 붙은 값은 AI가 한 번만 읽었습니다.
- **그래프까지 읽은 논문은 1편(arXiv 2507.00958)뿐입니다.** 나머지 7편은 본문에 적힌 값만 있습니다.
- `quote`가 비어 있습니다. 공개 저장소라 원문 대신 위치와 요약만 넣었습니다. **내부에서 새로 만들 때는 `quote`를 채워야** 자동 검증(`verify.py`)이 작동합니다.
- `train-format-demo/`는 형식을 보여주는 용도입니다.
- 비전 모델의 그래프 판독 정확도는 측정하지 않았습니다. 코드 테스트는 가짜 모델과 합성 그림으로 했습니다.
