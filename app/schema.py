"""혜택 공고문 구조화 스키마.

공고문(PDF/HWPX/HTML/이미지) → 이 스키마의 JSON으로 변환해 data/benefits/ 에 저장한다.
엔진(engine.py)은 이 JSON만 보고 판정하므로, 새 혜택 추가 = JSON 파일 추가.
"""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field


class Condition(BaseModel):
    no: int = Field(description="공고문 조건 순번 (1부터)")
    label: str = Field(description="조건 요약. 예: '만 19~34세 청년'")
    kind: Literal["numeric", "categorical", "manual"] = Field(
        description="numeric=Python 비교(나이·소득·보증금 등 연속형), "
        "categorical=LLM 판정(거주형태·취업상태 등 범주형), "
        "manual=서비스가 판정할 수 없어 사용자가 직접 확인해야 하는 조건"
    )
    field: Optional[str] = Field(None, description="비교할 사용자 프로필 필드 키 (fields.py 참고)")
    op: Optional[Literal["<=", ">=", "<", ">", "between", "eq", "in"]] = None
    value: Optional[float] = Field(None, description="numeric 비교 기준값 (금액은 만원, 소득은 기준중위소득 %)")
    min: Optional[float] = None
    max: Optional[float] = None
    expected: Optional[list[str]] = Field(None, description="categorical 허용값 목록. 예: ['true'] 또는 ['구직']")
    check_values: Optional[list[str]] = Field(None, description="이 값이면 미충족 대신 '확인 필요'로 판정. 예: ['학생', '기타']")
    rule_text: Optional[str] = Field(None, description="categorical/manual 조건을 LLM이 판정할 때 쓰는 자연어 규칙")
    margin_pct: Optional[float] = Field(
        None, description="자가 신고값이 기준값 ±이 비율(%) 안이면 '확인 필요'로 판정 (소득 추정 오차 대비)"
    )
    source_text: str = Field(description="해당 조건의 공고문 원문 문장")
    how_to_check: Optional[str] = Field(None, description="사용자가 직접 확인하는 방법")


class Document(BaseModel):
    name: str
    issuer: str = Field(description="발급처. 예: '정부24', '주민센터', '은행 앱'")
    url: Optional[str] = None
    note: Optional[str] = None


class Recipient(BaseModel):
    who: str = Field(description="실제로 돈/혜택을 받는 사람")
    payment: str = Field(description="지급 방식 (현금·계좌입금·대출·이자지원 등)")
    amount: str
    how_received: str = Field(description="받는 방법·시점")


class Period(BaseModel):
    type: Literal["always", "window", "monthly"]
    start: Optional[str] = Field(None, description="YYYY-MM-DD")
    end: Optional[str] = Field(None, description="YYYY-MM-DD")
    note: Optional[str] = None
    sample: bool = Field(False, description="true면 실제 공고 일정이 아닌 예시 일정")


class Alternative(BaseModel):
    when_fail: list[int] = Field(description="이 조건 번호들 중 하나라도 미충족이면 제안")
    benefit_id: Optional[str] = None
    text: str


class Benefit(BaseModel):
    id: str
    name: str
    agency: str
    summary: str
    tags: list[str]
    recipient: Recipient
    conditions: list[Condition]
    input_fields: list[str] = Field(description="신청 화면에서 입력해야 하는 정보")
    documents: list[Document]
    steps: list[str]
    apply_url: str
    apply_site: str
    period: Period
    alternatives: list[Alternative] = []
    source: str = Field(description="공고문 출처 (문서명·연도)")
    source_urls: list[str] = Field(default_factory=list, description="조건을 대조한 공식 출처 링크")
    checked_at: Optional[str] = Field(None, description="공식 출처와 대조한 날짜 (YYYY-MM-DD)")
    data_status: Literal["sample", "verified"] = "sample"
    polished: bool = Field(False, description="자동 수집한 원문을 읽기 쉬운 문구로 다듬었는지 (tools/polish_benefits.py)")
