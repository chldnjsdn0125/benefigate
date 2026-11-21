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


# 질문 순서 = dict 순서. type: int / bool / enum / multi
# input: 화면에서 보여줄 입력 방식 (ym=연·월 선택, region=시·도 선택, multi=복수 선택, 없으면 버튼 칩)
# when: 이 활동 상태를 고른 사람에게만 묻는 분기 질문 (게다가 혜택 조건이 그 정보를 필요로 할 때만 물음)
REGIONS = ["서울", "부산", "대구", "인천", "광주", "대전", "울산", "세종", "경기", "강원",
           "충북", "충남", "전북", "전남", "경북", "경남", "제주"]
ACTIVITIES = ["대학생", "취업준비생", "직장인", "아르바이트", "자영업자", "창업준비생", "군 복무 중", "미취업", "기타"]
# 월 소득 구간 (만원). 상한 None = 그 이상
INCOME_BRACKETS = {"소득 없음": (0, 0), "100만 원 미만": (1, 99), "100~200만 원 미만": (100, 199),
                   "200~300만 원 미만": (200, 299), "300~400만 원 미만": (300, 399), "400만 원 이상": (400, None)}
INCOME_SKIP = ["잘 모르겠어요", "답변 건너뛰기"]

# 관심 혜택 (Q7) → 혜택 데이터의 태그
INTERESTS = {"생활비 지원": ["현금"], "주거 지원": ["주거"], "금융 및 자산형성": ["자산형성"], "취업 및 일자리": ["취업"],
             "교육 및 장학금": ["교육"], "자격증 및 응시료": ["자격증"], "교통비 지원": ["교통"], "문화 및 여가": ["문화"],
             "창업 지원": ["창업"], "건강 및 의료": ["건강"],
             "임신·출산·육아": ["출산", "육아"], "돌봄 및 복지": ["돌봄"]}
ALL_INTERESTS = "모든 혜택 추천받기"

FIELDS: dict[str, dict] = {
    # ---- 공통 기본정보 (Q1~Q6, 모든 사용자에게 순서대로) ----
    "age": {"type": "int", "label": "만 나이", "unit": "세", "input": "ym", "basic": True,
            "question": "출생연월을 알려주세요.", "skip": True},
    "region": {"type": "enum", "label": "거주 지역", "options": REGIONS, "input": "region", "basic": True,
               "question": "주민등록상 거주 지역(시·도)은 어디인가요?", "skip": True},
    "living_with": {"type": "enum", "label": "함께 사는 사람", "options": ["혼자 거주", "부모님과 거주", "배우자와 거주", "기타"],
                    "basic": True, "question": "현재 누구와 거주하고 계신가요?", "skip": True},
    "housing_type": {"type": "enum", "label": "주거 형태", "options": ["자가", "전세", "월세", "기숙사", "기타"], "basic": True,
                     "question": "현재 주거 형태는 어떻게 되시나요?", "skip": True},
    "monthly_income": {"type": "int", "label": "월평균 개인 소득(세전)", "unit": "만원", "input": "income", "basic": True,
                       "question": "월평균 개인 소득은 어느 정도인가요?"},
    "activities": {"type": "multi", "label": "현재 활동", "options": ACTIVITIES, "input": "multi", "basic": True,
                   "question": "현재 어떤 활동을 하고 계신가요? (여러 개 고를 수 있어요)", "skip": True},
    "interests": {"type": "multi", "label": "관심 혜택", "options": [*INTERESTS, ALL_INTERESTS], "input": "multi",
                  "basic": True, "question": "어떤 분야의 혜택에 관심이 있으신가요? (여러 개 고를 수 있어요)"},
    # ---- 혜택 조건이 필요로 할 때만 묻는 추가 질문 ----
    "living_with_parents": {"type": "bool", "label": "부모님과 동거",
                            "question": "혼자 사시나요, 부모님과 함께 사시나요?", "chips": ["혼자 살아요", "부모님과 같이 살아요"]},
    "employment_status": {"type": "enum", "label": "일자리 상태", "options": ["재직", "구직", "자영업", "학생", "기타"],
                          "question": "지금 일을 하고 계신가요? (재직 / 구직 중 / 자영업 / 학생)"},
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
    # ---- 활동 상태별 분기 질문 (해당 활동 + 혜택 조건이 필요로 할 때만) ----
    "student_status": {"type": "enum", "label": "학적 상태", "options": ["재학", "휴학", "졸업예정"], "when": ["대학생"],
                       "question": "현재 학적 상태는 어떻게 되시나요?", "skip": True},
    "student_aid_bracket": {"type": "enum", "label": "학자금 지원구간",
                            "options": ["기초생활수급자", "차상위계층", "1~3구간", "4~6구간", "7~8구간", "9구간", "10구간", "모름"],
                            "when": ["대학생"],
                            "question": "학자금 지원구간을 알고 계신가요?", "skip": True},
    "job_search_months": {"type": "enum", "label": "취업 준비 기간",
                          "options": ["3개월 미만", "3~6개월 미만", "6개월~1년 미만", "1년 이상"], "when": ["취업준비생", "미취업"],
                          "question": "취업을 준비한 기간은 얼마나 되나요?"},
    "work_type": {"type": "enum", "label": "근무 형태", "options": ["정규직", "계약직", "아르바이트", "인턴", "프리랜서", "기타"],
                  "when": ["직장인", "아르바이트"], "question": "현재 근무 형태는 어떻게 되시나요?"},
    "business_registered": {"type": "bool", "label": "사업자등록 여부", "when": ["자영업자", "창업준비생"],
                            "question": "사업자등록을 하셨나요?", "chips": ["예", "아니요"]},
    "military_type": {"type": "enum", "label": "복무 형태", "options": ["현역", "사회복무요원", "기타"], "when": ["군 복무 중"],
                      "question": "현재 복무 형태는 어떻게 되시나요?"},
}
BASIC_FIELDS = [k for k, v in FIELDS.items() if v.get("basic")]

FIELD_ORDER = list(FIELDS)


def _known(v) -> bool:
    return v is not None and v != UNKNOWN


def employment_from_activities(acts: list[str]) -> str | None:
    """복수 활동 → 판정용 일자리 상태 (일하는 중이 우선: 대학생+아르바이트 = 재직)."""
    a = set(acts or [])
    if not a:
        return None
    if a & {"직장인", "아르바이트"}:
        return "재직"
    if "자영업자" in a:
        return "자영업"
    if a & {"취업준비생", "미취업", "창업준비생"}:
        return "구직"
    if "대학생" in a:
        return "학생"
    return "기타"


def normalize(p: dict) -> dict:
    """대화 답변으로 추론 가능한 값 채우기 (사용자가 다시 답할 필요 없게)."""
    p = dict(p)
    lw = p.get("living_with")
    if lw and lw != UNKNOWN and p.get("living_with_parents") is None:
        p["living_with_parents"] = lw == "부모님과 거주"
    if lw == "혼자 거주" and p.get("household_size") is None:
        p["household_size"] = 1
    if isinstance(p.get("activities"), list) and p["activities"]:  # 활동 선택이 있으면 그걸 기준으로 (대학생+알바 = 재직)
        p["employment_status"] = employment_from_activities(p["activities"])
    ht = p.get("housing_type")
    if ht == "부모님집" and p.get("living_with_parents") is None:
        p["living_with_parents"] = True
    if ht == "자가" and p.get("is_homeless") is None:
        p["is_homeless"] = False
    if ht in ("전세", "부모님집", "기숙사") and p.get("monthly_rent") is None:
        p["monthly_rent"] = 0
    if ht == "부모님집" and p.get("deposit") is None:
        p["deposit"] = 0
    if p.get("living_with_parents") is True and p.get("household_size") is None and _known(p.get("parent_household_size")):
        p["household_size"] = p["parent_household_size"]
    return p


def income_bounds(p: dict) -> tuple[int, int | None] | None:
    """소득을 구간으로 답했으면 (하한, 상한). 정확한 금액이 있으면 None."""
    r = p.get("monthly_income_range")
    if p.get("monthly_income") is None and isinstance(r, (list, tuple)) and len(r) == 2:
        return r[0], r[1]
    return None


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


INCOME_CEILING = 10000  # '400만 원 이상'처럼 상한이 없을 때 계산용 상한 (월 1억)


def resolve(field: str, p: dict):
    """필드 값 반환. None=아직 모름(역질문 대상), UNKNOWN=사용자가 모른다고 답함.
    소득을 구간으로 답했고 이 필드가 소득에 기대면 (하한값, 상한값) 튜플을 돌려준다."""
    deps = base_deps(field, p)
    bounds = income_bounds(p) if "monthly_income" in deps else None
    if bounds:
        lo, hi = bounds
        if any(p.get(d) is None for d in deps if d != "monthly_income"):
            return None
        if any(p.get(d) == UNKNOWN for d in deps if d != "monthly_income"):
            return UNKNOWN
        calc = DERIVED[field]["calc"] if field in DERIVED else (lambda q: q["monthly_income"])
        return (round(calc({**p, "monthly_income": lo}), 1),
                round(calc({**p, "monthly_income": hi if hi is not None else INCOME_CEILING}), 1))
    if field in DERIVED:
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
