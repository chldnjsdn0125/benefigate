"""사용자 프로필 슬롯 정의 + 파생 필드 계산.

LLM은 대화를 이 슬롯 JSON으로 바꾸고, Python은 비어 있는(None) 슬롯을 찾아 역질문한다.
금액 단위는 모두 '만원'.
"""
from __future__ import annotations

UNKNOWN = "UNKNOWN"  # 사용자가 '모름'이라고 답한 값 → 판정 시 '확인 필요'

# 2026년 기준 중위소득 (월, 만원) — 보건복지부 고시. 프로토타입용, 매년 갱신 필요.
MEDIAN_INCOME_2026 = {1: 256.4, 2: 419.9, 3: 535.9, 4: 649.5, 5: 755.6, 6: 855.7}


def median_income(size: int) -> float:
    size = max(1, int(size))
    if size in MEDIAN_INCOME_2026:
        return MEDIAN_INCOME_2026[size]
    return MEDIAN_INCOME_2026[6] + (size - 6) * 100.1


# 질문 순서 = dict 순서. type: int / bool / enum
FIELDS: dict[str, dict] = {
    "age": {"type": "int", "label": "만 나이", "unit": "세",
            "question": "만 나이가 어떻게 되세요?"},
    "housing_type": {"type": "enum", "label": "주거 형태", "options": ["월세", "전세", "자가", "부모님집", "기타"],
                     "question": "지금 사는 집은 월세, 전세, 자가, 부모님 집 중 어떤 형태인가요?"},
    "living_with_parents": {"type": "bool", "label": "부모님과 동거",
                            "question": "혼자 사시나요, 부모님과 함께 사시나요?", "chips": ["혼자 살아요", "부모님과 같이 살아요"]},
    "region": {"type": "enum", "label": "거주 지역", "options": ["서울", "경기", "인천", "그 외 지역"],
               "question": "지금 사는 지역(시·도)이 어디인가요?"},
    "employment_status": {"type": "enum", "label": "일자리 상태", "options": ["재직", "구직", "자영업", "학생", "기타"],
                          "question": "지금 일을 하고 계신가요? (재직 / 구직 중 / 자영업 / 학생)"},
    "monthly_income": {"type": "int", "label": "본인 월 소득(세전)", "unit": "만원",
                       "question": "본인의 월 소득(세전)은 대략 얼마인가요? 소득이 없으면 0이라고 해주세요."},
    "deposit": {"type": "int", "label": "보증금", "unit": "만원",
                "question": "보증금은 얼마인가요? (예: 1000만원)"},
    "monthly_rent": {"type": "int", "label": "월세", "unit": "만원",
                     "question": "월세는 한 달에 얼마인가요? (관리비 제외)"},
    "is_homeless": {"type": "bool", "label": "무주택 여부",
                    "question": "본인(또는 같은 세대원) 명의로 된 집이 있나요?", "chips": ["집 없어요", "있어요"]},
    "is_household_head": {"type": "bool", "label": "세대주 여부",
                          "question": "주민등록상 세대주이신가요? (이사하면서 세대주가 될 예정이어도 괜찮아요)", "chips": ["네, 세대주예요", "아니요"]},
    "household_size": {"type": "int", "label": "청년가구 인원", "unit": "명",
                       "question": "지금 같이 사는 사람은 본인 포함 몇 명인가요?"},
    "parent_monthly_income": {"type": "int", "label": "부모님 가구 월 소득", "unit": "만원",
                              "question": "부모님 가구의 월 소득은 대략 얼마인가요? 모르시면 '모름'이라고 해주세요."},
    "parent_household_size": {"type": "int", "label": "원가구 인원(본인·부모 포함)", "unit": "명",
                              "question": "부모님 가구는 본인 포함 몇 명인가요? (예: 부모님 두 분 + 본인 = 3명)"},
    "assets": {"type": "int", "label": "재산(보증금·예금·차량 등)", "unit": "만원",
               "question": "보증금·예적금·자동차 등을 합친 재산은 대략 얼마인가요? 모르시면 '모름'이라고 해주세요."},
}
FIELD_ORDER = list(FIELDS)


def _known(v) -> bool:
    return v is not None and v != UNKNOWN


def normalize(p: dict) -> dict:
    """대화 답변으로 추론 가능한 값 채우기 (사용자가 다시 답할 필요 없게)."""
    p = dict(p)
    ht = p.get("housing_type")
    if ht == "부모님집" and p.get("living_with_parents") is None:
        p["living_with_parents"] = True
    if ht == "자가" and p.get("is_homeless") is None:
        p["is_homeless"] = False
    if ht in ("전세", "부모님집") and p.get("monthly_rent") is None:
        p["monthly_rent"] = 0
    if ht == "부모님집" and p.get("deposit") is None:
        p["deposit"] = 0
    if p.get("living_with_parents") is True and p.get("household_size") is None and _known(p.get("parent_household_size")):
        p["household_size"] = p["parent_household_size"]
    return p


# 파생 필드: 계산에 필요한 기본 필드 목록과 계산식
def _youth_income_pct(p):
    return p["monthly_income"] / median_income(p["household_size"]) * 100


def _parent_income_pct(p):
    total = p["parent_monthly_income"] + (p["monthly_income"] if _known(p.get("monthly_income")) else 0)
    return total / median_income(p["parent_household_size"]) * 100


def _family_income_pct(p):
    if p["living_with_parents"]:
        return _parent_income_pct(p)
    return _youth_income_pct(p)


def _family_deps(p) -> list[str]:
    if p.get("living_with_parents") is True:
        return ["living_with_parents", "monthly_income", "parent_monthly_income", "parent_household_size"]
    return ["living_with_parents", "monthly_income", "household_size"]


DERIVED = {
    "youth_income_pct": {"label": "청년가구 소득(기준중위소득 대비)", "unit": "%",
                         "deps": lambda p: ["monthly_income", "household_size"], "calc": _youth_income_pct},
    "parent_income_pct": {"label": "원가구 소득(기준중위소득 대비)", "unit": "%",
                          "deps": lambda p: ["monthly_income", "parent_monthly_income", "parent_household_size"],
                          "calc": _parent_income_pct},
    "family_income_pct": {"label": "가구 소득(기준중위소득 대비)", "unit": "%",
                          "deps": _family_deps, "calc": _family_income_pct},
    "annual_income": {"label": "연 소득", "unit": "만원",
                      "deps": lambda p: ["monthly_income"], "calc": lambda p: p["monthly_income"] * 12},
}


def base_deps(field: str, p: dict) -> list[str]:
    if field in DERIVED:
        return DERIVED[field]["deps"](p)
    return [field]


def resolve(field: str, p: dict):
    """필드 값 반환. None=아직 모름(역질문 대상), UNKNOWN=사용자가 모른다고 답함."""
    if field in DERIVED:
        deps = base_deps(field, p)
        vals = [p.get(d) for d in deps]
        if any(v is None for v in vals):
            return None
        if any(v == UNKNOWN for v in vals):
            return UNKNOWN
        return round(DERIVED[field]["calc"](p), 1)
    return p.get(field)


def field_label(field: str) -> str:
    return (DERIVED.get(field) or FIELDS.get(field) or {"label": field})["label"]


def field_unit(field: str) -> str:
    return (DERIVED.get(field) or FIELDS.get(field) or {}).get("unit", "")
