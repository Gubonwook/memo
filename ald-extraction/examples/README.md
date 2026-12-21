# 예시 데이터

작성 규칙은 [../DATASET_GUIDE.md](../DATASET_GUIDE.md)에 있습니다. **사람이 확인한 기록은 아직 없습니다.**

| 경로 | 내용 |
|---|---|
| `records/*.json` | 원본. 논문 1편 = 파일 1개 (8편, 실험 108건) |
| `schema.json` | JSON 스키마 |
| `brain/` | 듀얼 브레인 노트. `index.md`부터 읽기 |
| `chunks.jsonl` | 검색용 조각 |
| `measurements.csv` | 측정값 표 (엑셀용) |
| `train-format-demo/` | 학습 파일 형식 견본. 학습에 쓰지 말 것 |

`records/` 외에는 모두 아래 명령으로 다시 만듭니다.

```bash
cd ../code && export ALD_DATA_DIR=../examples
ald-extract export-notes ../examples/brain --redact
ald-extract export-chunks ../examples/chunks.jsonl --redact
ald-extract export-train ../examples/train-format-demo --allow-unverified --redact
ald-extract export-csv ../examples/measurements.csv
```
