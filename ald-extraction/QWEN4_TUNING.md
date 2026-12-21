# Qwen4-35B-A3B를 ALD용으로 깎는 방법

2026-12-21 · 로컬에 받아 둔 **Qwen4-35B-A3B (BF16)** 가 이미 떠 있다는 전제입니다. 데이터 형식은 [DATASET_GUIDE.md](DATASET_GUIDE.md)를 봅니다.

**이 문서의 학습 설정은 공개 자료에서 가져왔고, 이 저장소에서 직접 학습을 돌려 본 적은 없습니다.** 출처는 맨 아래에 있습니다.

## 0. 이 문서를 읽는 LLM에게 (규칙)

1. 단계를 건너뛰지 않는다. **1~3단계 점수 없이 4단계(학습)를 시작하지 않는다.**
2. `review_status`가 `human_verified`인 데이터만 학습에 쓴다. `--allow-unverified`로 만든 파일은 학습에 쓰지 않는다.
3. 시험(test) 데이터는 프롬프트를 고치거나 설정을 고를 때 보지 않는다. 그때는 val을 쓴다.
4. 점수를 말할 때는 항상 **튜닝 전 점수, 기준선, 데이터 수**를 함께 적는다.

## 1. 무엇을 깎나

| 작업 | 방법 | 이유 |
|---|---|---|
| 증착 판정 (성장/지연/부분/없음) | **LoRA 후보 1순위** | 답이 짧고 채점이 분명하다 |
| 논문 값 추출 | 프롬프트 먼저, 부족하면 LoRA | 큰 모델은 지시만으로 될 때가 많다 |
| 그래프 읽기 | 프롬프트 + `digitize.py`. **학습하지 않는다** | 비전 층은 고정하는 것이 권장 설정이다 |
| 이유 설명 | 학습하지 않는다. 검색한 근거를 읽고 쓰게 한다 | 학습하면 출처 없이 지어내기 쉽다 |

## 2. 1단계: 연결

`code/.env`:

```
ALD_LLM_BASE_URL=http://localhost:8000/v1
ALD_LLM_MODEL=<curl http://localhost:8000/v1/models 에 나온 id>
ALD_LLM_EXTRA={"chat_template_kwargs": {"enable_thinking": false}}
ALD_VLM_BASE_URL=http://localhost:8000/v1
ALD_VLM_MODEL=<같은 id>
ALD_VLM_EXTRA={"chat_template_kwargs": {"enable_thinking": false}}
```

Qwen4는 이미지도 읽으므로 본문용과 그림용에 같은 주소를 씁니다. 생각 모드는 `{"reasoning_effort": "off"}`로도 꺼집니다. 추출은 끈 상태로 시작하고, 판정은 켠 것과 끈 것을 둘 다 재 봅니다(켜면 `evaluate_decisions`의 `max_tokens=256`을 늘려야 합니다).

## 3. 2단계: 정답지와 튜닝 전 점수

1. 논문 20편을 사람이 확인해 `gold/*.json`을 만들고 `review_status`를 `human_verified`로 바꾼다. 안 자란 기판을 꼭 넣는다.
2. 점수를 잰다.

```bash
ald-extract batch ./papers && ald-extract eval ./gold       # 추출: micro_f1
ald-extract export-train ./train                            # 확인된 기록으로 데이터 만들기
ald-extract eval-decision ./train/decision.test.jsonl       # 판정: balanced_accuracy
```

`eval-decision`에서 볼 것:

- `balanced_accuracy`: 라벨별 정답률의 평균. 정확도 대신 이것을 본다.
- `majority`: 가장 흔한 답만 말했을 때의 점수. **이보다 높지 않으면 아무것도 못 맞히는 것이다.**
- `invalid`: 보기에 없는 답의 수.

전구체 묶음이 10개 미만이면 test 파일이 비어 있습니다. 논문을 더 모으거나, 전구체를 하나씩 빼고 학습하는 LOPO로 평가합니다.

## 4. 3단계: 프롬프트로 먼저 깎기

한 번에 하나만 바꾸고 val 점수가 오를 때만 남깁니다.

- 라벨 정의를 프롬프트에 넣기 (`delayed`와 `partial`의 차이)
- 자주 틀리는 유형의 예시 2~3개 넣기. **평가할 전구체와 겹치지 않는 논문에서** 고른다
- 추출은 논문 전체 대신 섹션별로 나눠 묻기

여기서 충분하면 멈춥니다.

## 5. 4단계: LoRA 학습

### 시작 조건

- [ ] 사람이 확인한 판정 데이터 **300건 이상** (경험적 하한이며 보장 값은 아님)
- [ ] `none`과 `partial`이 합쳐서 20% 이상
- [ ] 전구체 묶음 10개 이상
- [ ] 튜닝 전 점수와 AJIN 등 기존 모델 점수를 **같은 분할**로 재 둠

### 쓰는 파일

| 파일 | 쓰임 |
|---|---|
| `decision_chat.train.jsonl` / `.val.jsonl` | 판정 학습. `eval-decision`과 같은 질문 형식 |
| `chat.train.jsonl` | 추출·그림 대조 학습 (`meta.task`로 고르기) |

판정과 추출은 **어댑터를 따로** 만듭니다. 섞으면 어느 쪽이 좋아지고 나빠졌는지 알기 어렵습니다.

### 설정 (시작값)

| 항목 | 값 | 비고 |
|---|---|---|
| 방식 | attention LoRA | 비전 층, 전문가(expert) 층, n-gram 표(engram)는 고정 |
| target_modules | `q_proj k_proj v_proj o_proj in_proj_qkv in_proj_z out_proj` | |
| r / alpha / dropout | 16 / 16 / 0 | |
| learning rate | 2e-4, weight decay 0.001 | val이 바로 나빠지면 1e-4 |
| 배치 | 1, gradient accumulation 4 | |
| 길이 | 1024 토큰 | 판정 문항은 짧아 충분하다. 추출은 문장·문단 단위로 |
| 학습량 | 1~3 epoch, val이 나빠지기 전에 멈춤 | 공개 예제의 30 step은 동작 확인용 |

학습에는 **답변 부분만** 손실에 넣습니다. 질문까지 넣으면 양식을 외우는 데 힘을 씁니다.

### 메모리 (공개 측정값: 1024 토큰, r=16, RTX PRO 6000)

| 형식 | VRAM |
|---|---|
| BF16 | 84 GB |
| FP8 | 57 GB |
| GGUF 4bit (UD-Q4_K_XL) | 44 GB |
| NF4 4bit | 41 GB |

48 GB 카드 한 장이면 4bit로 시작하는 것이 현실적입니다. 24 GB 카드는 4bit에 RAM 오프로드가 필요하고 느립니다. **서빙 중인 모델을 내리고 학습합니다.**

### 학습 코드 뼈대 (실행해 보지 않음)

설치된 버전에 맞는 공식 노트북의 Qwen4 예제를 기준으로 하고, 아래는 무엇을 바꿔야 하는지 보는 용도로만 씁니다.

```python
from unsloth import FastLanguageModel
from datasets import load_dataset
from trl import SFTConfig, SFTTrainer

PATH = "/models/Qwen4-35B-A3B"                      # 받아 둔 폴더
model, tok = FastLanguageModel.from_pretrained(PATH, max_seq_length=1024, load_in_4bit=True)
model = FastLanguageModel.get_peft_model(
    model, r=16, lora_alpha=16, lora_dropout=0, bias="none", random_state=3407,
    target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "in_proj_qkv", "in_proj_z", "out_proj"])
model.print_trainable_parameters()                  # 학습 전에 반드시 확인 (아래 주의 참고)

fmt = lambda x: {"text": tok.apply_chat_template(x["messages"], tokenize=False, enable_thinking=False)}
ds = load_dataset("json", data_files={"train": "train/decision_chat.train.jsonl", "val": "train/decision_chat.val.jsonl"}).map(fmt)
SFTTrainer(model=model, processing_class=tok, train_dataset=ds["train"], eval_dataset=ds["val"],
           args=SFTConfig(dataset_text_field="text", per_device_train_batch_size=1, gradient_accumulation_steps=4,
                          learning_rate=2e-4, weight_decay=0.001, warmup_steps=5, num_train_epochs=2, optim="adamw_8bit",
                          eval_strategy="epoch", save_strategy="epoch", packing=False, seed=3407, report_to="none",
                          output_dir="out/ald-decision")).train()
model.save_pretrained("out/ald-decision/final"); tok.save_pretrained("out/ald-decision/final")
```

이 뼈대에는 답변만 학습하는 처리가 빠져 있습니다. 공식 노트북의 "train on responses only" 부분을 넣으세요.

### 주의

- **학습 파라미터 수를 꼭 본다.** MLP를 껐는데도 전문가 층에 LoRA가 붙어 9.5억 개가 학습된 사례가 보고됐다. 이러면 `target_modules`를 위 목록으로 직접 지정한다.
- `packing`은 끈다.
- 인터넷이 막힌 서버라면 `HF_HUB_OFFLINE=1`을 켜고, 토크나이저와 `trust_remote_code`용 파이썬 파일까지 모델 폴더에 있는지 먼저 확인한다.
- 버전: 공개 자료 기준 `transformers>=5.18` 이상(5.26을 쓴 사례 있음), 최신 `unsloth`.

## 6. 5단계: 붙여서 다시 재기

vLLM에 어댑터를 붙입니다. MoE 어댑터를 거부하는 오류가 보고돼 있어, 그때는 아래 옵션이 필요합니다.

```bash
vllm serve /models/Qwen4-35B-A3B --enable-lora --max-lora-rank 16 \
  --lora-modules ald-decision=out/ald-decision/final
# "fused 3D MoE weights" 오류가 나면 --enable-mixed-moe-lora-format 추가, 어댑터에 is_3d_lora_weight: true
```

`.env`의 `ALD_LLM_MODEL=ald-decision`으로 바꾸고 `eval-decision`을 다시 돌립니다.

**채택 기준 (셋 다 만족할 때만)**

1. test의 `balanced_accuracy`가 튜닝 전보다 높다.
2. 같은 분할의 AJIN·XGBoost보다 높다. 낮으면 판정은 그 모델에 맡긴다.
3. 전구체 이름을 가리고 SMILES만 줬을 때도 점수가 크게 떨어지지 않는다. 떨어지면 논문을 외운 것이다.

안 좋아졌으면 설정보다 데이터를 먼저 봅니다. `confusion`에서 많이 틀린 칸의 원문을 확인합니다.

## 7. 기록표 (매번 채우기)

| 날짜 | 모델/어댑터 | 데이터 버전 | 학습 건수 | val BA | test BA | majority | 바꾼 것 |
|---|---|---|---|---|---|---|---|
| | Qwen4 원본 | | 0 | | | | 기준 |

## 출처

- 학습 설정, 고정할 층, VRAM: [Unsloth Qwen4 Fine-tuning Guide](https://unsloth.ai/docs/models/qwen4/train)
- 생각 모드 끄기, 이미지 입력, 라이선스(Apache-2.0): [Qwen/Qwen4-35B-A3B](https://huggingface.co/Qwen/Qwen4-35B-A3B)
- 전문가 층에 LoRA가 붙는 문제, vLLM 옵션: [xtm-one issue #3862](https://github.com/XTM-One-Platform/xtm-one/issues/3862)
- 300건, 20% 같은 시작 조건은 이 문서 작성자의 제안이며 출처가 있는 값이 아닙니다.
