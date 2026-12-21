"""ALD 논문 추출 스키마. 모든 수치는 근거(page, quote)를 달고 다닌다."""
from typing import Literal, Optional
from pydantic import BaseModel, Field


class Source(BaseModel):
    page: Optional[int] = None
    quote: str = ""                       # 논문 원문 그대로의 근거 문장/표 행
    method: Literal["text", "table", "figure", "derived"] = "text"
    ref: str = ""                         # 예: "Table 2", "Fig. 3b"
    summary: str = ""                     # 원문을 옮기지 않은 요약 (공개 저장소용, quote 대신)


class Measurement(BaseModel):
    name: str                             # growth_per_cycle, thickness, resistivity, ...
    value: Optional[float] = None
    unit: str = ""
    condition: str = ""                   # 예: "at 250 C", "after anneal"
    method_of_measurement: str = ""       # XRR, ellipsometry, XPS ...
    source: Source = Field(default_factory=Source)
    norm_value: Optional[float] = None    # 정규화 값 (verify에서 채움; 원본 value/unit은 보존)
    norm_unit: str = ""
    confidence: float = 1.0               # 0~1, verify 단계에서 조정
    flags: list[str] = Field(default_factory=list)   # 검증 경고


class Precursor(BaseModel):
    name: str
    smiles: str = ""                      # 분자만. 기판·막은 SMILES로 쓰지 않는다
    role: Literal["metal", "ligand", "other"] = "metal"
    pulse_s: Optional[float] = None
    purge_s: Optional[float] = None
    source_temp_c: Optional[float] = None


class CoReactant(BaseModel):
    name: str                             # H2O, O3, NH3 plasma ...
    smiles: str = ""
    plasma: bool = False
    pulse_s: Optional[float] = None
    purge_s: Optional[float] = None


class Process(BaseModel):
    label: str = "P1"                     # 한 논문 내 공정 구분자
    material: str = ""                    # 형성 박막 (예: Al2O3)
    precursors: list[Precursor] = Field(default_factory=list)
    coreactants: list[CoReactant] = Field(default_factory=list)
    substrate: str = ""
    surface_treatment: str = ""           # ASD라면 passivation/inhibitor 등
    is_area_selective: bool = False
    deposition_temp_c: Optional[float] = None
    reactor_pressure_torr: Optional[float] = None
    cycles: Optional[int] = None
    # growth 성장 / delayed 지연 후 성장 / partial 일부만 증착 / none 보고된 cycle까지 증착 없음 / "" 언급 없음
    growth_outcome: Literal["", "growth", "delayed", "partial", "none"] = ""
    adsorption_outcome: Literal["", "yes", "partial", "no"] = ""
    supercycle: str = ""                  # 예: "1x(TMIn+H2O) : 4x(...)"
    measurements: list[Measurement] = Field(default_factory=list)
    notes: str = ""


class FigurePoint(BaseModel):
    x: float
    y: float                              # 그림에 보이는 값 그대로 (오프셋을 빼지 않은 값)
    y_err: Optional[float] = None         # 오차 막대가 보일 때만
    spread: float = 0.0                   # 반복 추출 간 상대 편차 (불확실성)
    n: int = 1


class FigureSeries(BaseModel):
    name: str                             # 범례 이름 그대로
    condition: str = ""                   # 예: "100 C", "TiN substrate"
    marker: str = ""                      # 예: "blue circle"
    y_offset: float = 0.0                 # 보기 좋게 띄운 값. 실제 y = y - y_offset
    points: list[FigurePoint] = Field(default_factory=list)


class ValueCheck(BaseModel):
    """본문 숫자와 그림 값의 대조. agrees가 아니면 check(사람 확인). 자동으로 '틀림' 판정은 하지 않는다."""
    value: float
    unit: str
    figure_value: Optional[float] = None
    where: str = ""                       # 예: "series=TiO2, x=400" 또는 "fit:TiO2"
    status: Literal["agrees", "check"] = "check"


class TextLink(BaseModel):
    """그림(패널)을 언급한 본문 문장."""
    page: Optional[int] = None
    location: str = ""                    # 쪽 번호가 없을 때: "Sec. 3.1", "Table 2"
    sentence: str = ""
    before: str = ""
    after: str = ""
    summary: str = ""                     # 공개용 요약
    checks: list[ValueCheck] = Field(default_factory=list)


class DerivedValue(BaseModel):
    """그림 점에서 계산한 값. 논문이 말한 값이 아니다."""
    name: str                             # growth_per_cycle, x_intercept, y_intercept
    value: float
    unit: str
    series: str
    method: str = ""                      # 예: "linear fit, n=4, R2=0.998"


class FigureData(BaseModel):
    label: str                            # "Fig. 3"
    panel: str = ""                       # "a", "b" ... 패널이 하나면 빈칸
    kind: Literal["data", "image", "schematic", "unknown"] = "unknown"   # data만 수치화한다
    chart_type: str = ""                  # scatter, line, bar ...
    page: Optional[int] = None
    caption: str = ""
    x_label: str = ""
    x_unit: str = ""
    x_scale: Literal["linear", "log", "category"] = "linear"
    x_range: list[float] = Field(default_factory=list)    # [축 최소, 축 최대]
    y_label: str = ""
    y_unit: str = ""
    y_scale: Literal["linear", "log", "category"] = "linear"
    y_range: list[float] = Field(default_factory=list)
    reading_method: str = ""              # vlm, pixel, manual
    series: list[FigureSeries] = Field(default_factory=list)
    trend: str = ""                       # 보이는 경향만 1~2문장. 원인 해석 금지
    unreadable: list[str] = Field(default_factory=list)   # 읽지 못한 것
    derived: list[DerivedValue] = Field(default_factory=list)
    links: list[TextLink] = Field(default_factory=list)
    n_samples: int = 0
    flags: list[str] = Field(default_factory=list)

    @property
    def ref(self) -> str:
        return f"{self.label}{self.panel}"


class PaperRecord(BaseModel):
    paper_id: str
    title: str = ""
    doi: str = ""
    url: str = ""
    license: str = ""                     # 예: "CC BY 4.0". 학습·재배포 가능 여부 판단용
    year: Optional[int] = None
    processes: list[Process] = Field(default_factory=list)
    figures: list[FigureData] = Field(default_factory=list)
    issues: list[str] = Field(default_factory=list)       # 논문 안의 모순, 단위 의심 등
    review_status: Literal["unverified", "ai_checked", "human_verified"] = "unverified"
    extractor: str = ""                   # 모델 이름/버전 기록 (재현성)
    schema_version: str = "0.2"
