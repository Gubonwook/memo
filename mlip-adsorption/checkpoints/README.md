# EquFlashV2, eSEN-30M-OAM, BAM-V2-Athena 체크포인트

확인일: 2026-12-01. 이 디렉터리는 **다운로드 링크와 스크립트만** 보관합니다. 원본 모델 가중치는 공식 배포처에서 직접 내려받습니다.

| 모델 | 파일 / 용량(대략) | 원본 다운로드 | 코드 | 접근 조건 |
|---|---|---|---|---|
| EquFlashV2-OAM | `equflashv2_oam.pt` | [SamsungDS/GGNN 공식 Figshare 링크](https://figshare.com/ndownloader/files/65435007) | [SamsungDS/GGNN](https://github.com/SamsungDS/GGNN) | 공개. 코드 저장소와 Figshare의 라이선스 표기가 다를 수 있으므로 재배포 전 검토 필요 |
| EquFlashV2-OMat24 | `equflashv2_omat24.pt` | [SamsungDS/GGNN 공식 Figshare 링크](https://figshare.com/ndownloader/files/66275102) | [SamsungDS/GGNN](https://github.com/SamsungDS/GGNN) | 공개. 재배포 조건 확인 |
| eSEN-30M-OAM | `esen_30m_oam.pt` / 약 362 MB | [Meta OMAT24 Hugging Face 파일](https://huggingface.co/facebook/OMAT24/blob/main/esen_30m_oam.pt) | [facebookresearch/fairchem](https://github.com/facebookresearch/fairchem) | Hugging Face 계정으로 사용 조건 수락 및 인증 필요 |
| BAM-V2-Athena-OAM | `race-v2.1-9m-oam-replay-weights.pkl` / 36.1 MB | [myung-group/BAM_V2 공식 Release](https://github.com/myung-group/BAM_V2/releases/download/race-v2.1/race-v2.1-9m-oam-replay-weights.pkl) | [myung-group/BAM_V2](https://github.com/myung-group/BAM_V2) | 공개, MIT로 표기 |

## 다운로드

이 위치에서 실행하거나, 저장소 최상위 위치에서 `bash mlip-adsorption/checkpoints/download_checkpoints.sh <모델>`로 실행하세요.

```bash
bash download_checkpoints.sh equflashv2-oam
bash download_checkpoints.sh equflashv2-omat24
bash download_checkpoints.sh bam-v2-athena
```

eSEN은 우선 [Meta OMAT24](https://huggingface.co/facebook/OMAT24)에서 사용 조건에 동의하고, 로컬 환경에서 로그인한 후 다운로드합니다.

```bash
python -m pip install -U huggingface_hub
hf auth login
bash download_checkpoints.sh esen-30m-oam
```

다운로드한 가중치는 이 폴더의 `weights/`에 저장되고 `.gitignore`로 Git 추적에서 제외됩니다. `all` 옵션은 OAM EquFlashV2, BAM, eSEN 3개를 순서대로 다운로드하며, eSEN 인증이 없으면 해당 단계에서 실패할 수 있습니다.

### BAM 전체 체크포인트

기본 스크립트는 추론에 적합한 weights-only 버전(36.1 MB)을 받습니다. 학습 상태까지 포함한 전체 체크포인트(약 859 MB)는 [공식 GitHub Release](https://github.com/myung-group/BAM_V2/releases/download/race-v2.1/race-v2.1-9m-oam-replay.pkl)에서 별도로 받으세요. Matbench Discovery 모델 등록 파일에서 weights-only가 평가에 사용한 EMA 파라미터와 동일한 배열이라고 명시합니다.

### MLIP 계산 관련 주의

- 이 셋은 코드/프레임워크가 서로 다릅니다. `.pt`와 `.pkl`을 동일한 계산기에서 그대로 교환할 수 없습니다.
- BAM은 JAX의 `race_v2` 추론 구현으로 평가되었습니다. [Matbench 등록 설명](https://github.com/janosh/matbench-discovery/blob/main/matbench_discovery/models/bam_v2/readme.md)과 [모델 메타데이터](https://github.com/janosh/matbench-discovery/blob/main/matbench_discovery/models/bam_v2/race-v2.1-9m-oam-replay.yml)를 참고하세요.
- eSEN-30M-OAM은 OMat24 사전학습 후 MPtrj+sAlex 추가 학습된 모델입니다. [공식 모델 카드](https://huggingface.co/facebook/OMAT24)에서 순수 OMat24 체크포인트와 구분하세요.
- Al₂O₃/SiO₂ 표면의 TMA 흡착·반응 에너지는 Matbench Discovery 점수만으로 정확도를 판단할 수 없습니다. 슬랩, 기체 TMA, 흡착계의 에너지 기준을 통일하고 DFT 표본으로 검증하는 것이 필요합니다.

## 출처

- [삼성 GGNN 체크포인트 목록](https://github.com/SamsungDS/GGNN#checkpoints)
- [Meta OMAT24 체크포인트 목록](https://huggingface.co/facebook/OMAT24)
- [BAM-V2-Athena 공식 GitHub Release](https://github.com/myung-group/BAM_V2/releases/tag/race-v2.1)
- [Hugging Face `hf download` 공식 문서](https://huggingface.co/docs/huggingface_hub/guides/cli#hf-download)
