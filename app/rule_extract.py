"""API 키가 없을 때 쓰는 규칙 기반 추출기 (데모·테스트용 폴백).

LLM 추출(llm.py)과 같은 형태의 dict를 돌려준다:
{"updates": {...}, "unknown_fields": [...], "wants_result": bool, "facts": [...]}
"""
from __future__ import annotations

import re

from .fields import FIELDS

MONEY = r"([0-9][0-9,.]*\s*억(?:\s*[0-9][0-9,.]*\s*천)?(?:\s*[0-9][0-9,.]*\s*백)?(?:\s*[0-9][0-9,.]*)?\s*(?:만\s*원?|만|원)?|[0-9][0-9,.]*\s*천\s*(?:만\s*원?|만)?|[0-9][0-9,.]*\s*(?:만\s*원?|만|원)?)"


def parse_money(s: str) -> int | None:
    """'1억 2천' → 12000, '5천만원' → 5000, '50만' → 50, '300' → 300 (만원 단위)."""
    s = s.replace(",", "").replace(" ", "")
    if not re.search(r"\d", s):
        return None
    total = 0.0
    m = re.match(r"([\d.]+)억(.*)", s)
    if m:
        total += float(m.group(1)) * 10000
        s = m.group(2)
    m = re.match(r"([\d.]+)천(.*)", s)
    if m:
        total += float(m.group(1)) * 1000
        s = m.group(2)
    m = re.match(r"([\d.]+)백(.*)", s)
    if m:
        total += float(m.group(1)) * 100
        s = m.group(2)
    m = re.match(r"([\d.]+)(만원|만|원)?", s)
    if m:
        n = float(m.group(1))
        if m.group(2) == "원" and n >= 10000:
            n /= 10000
        total += n
    return int(round(total))


# 네/예/응은 대답 맨 앞에 올 때만 긍정으로 본다 ("세대주예요"의 "예"를 긍정으로 오인하지 않게)
YES = re.compile(r"^\s*(?:네|예|응)(?![가-힣])|맞아|그렇|있어|있습니다|있음|ㅇㅇ")
NO = re.compile(r"(아니|없어|없습니다|없음|안\s*해|아닙|ㄴㄴ)")


def extract(text: str, pending: list[str]) -> dict:
    t = text.strip()
    u: dict = {}

    if m := re.search(r"(?:만\s*)?(\d{2})\s*(?:살|세)", t):
        u["age"] = int(m.group(1))

    if re.search(r"부모님?\s*(?:집|댁)|본가", t) and not re.search(r"나와|독립|따로", t):
        u["housing_type"] = "부모님집"
    elif re.search(r"월세", t):
        u["housing_type"] = "월세"
    elif re.search(r"전세", t):
        u["housing_type"] = "전세"
    elif re.search(r"자가|내\s*집|집을?\s*샀|집주인", t):
        u["housing_type"] = "자가"

    if re.search(r"부모님?(?:이랑|과|와|하고)?\s*(?:같이|함께)\s*(?:살|거주)", t):
        u["living_with_parents"] = True
    elif re.search(r"자취|혼자\s*(?:살|거주)|독립|따로\s*(?:살|거주)|나와\s*살", t):
        u["living_with_parents"] = False
        if re.search(r"혼자", t):
            u["household_size"] = 1

    if re.search(r"취준|취업\s*준비|구직|백수|퇴사|무직|일\s*(?:안|없)|쉬고", t):
        u["employment_status"] = "구직"
    elif re.search(r"프리랜서|자영업|사업", t):
        u["employment_status"] = "자영업"
    elif re.search(r"직장|회사|재직|다니고|근무|알바|아르바이트|일하", t):
        u["employment_status"] = "재직"
    elif re.search(r"학생|재학|대학", t):
        u["employment_status"] = "학생"

    if m := re.search(r"보증금\s*(?:은|이|는)?\s*" + MONEY, t):
        u["deposit"] = parse_money(m.group(1))
    if m := re.search(r"월세\s*(?:는|가|은)?\s*" + MONEY, t):
        if re.search(r"\d", m.group(1)):
            u["monthly_rent"] = parse_money(m.group(1))
    if re.search(r"서울", t):
        u["region"] = "서울"
    elif re.search(r"경기|수원|성남|용인|고양|부천|안양|화성", t):
        u["region"] = "경기"
    elif re.search(r"인천", t):
        u["region"] = "인천"
    elif re.search(r"부산|대구|광주|대전|울산|세종|강원|충북|충남|전북|전남|경북|경남|제주|지방", t):
        u["region"] = "그 외 지역"
    if re.search(r"연봉|월급", t) and "employment_status" not in u:
        u["employment_status"] = "재직"
    if m := re.search(r"(?:연봉|연\s*소득|1년에)\s*(?:은|이|는)?\s*" + MONEY, t):
        u["monthly_income"] = round(parse_money(m.group(1)) / 12)
    elif m := re.search(r"(?:월급|월\s*소득|월\s*수입|한\s*달(?:에)?|(?<![가-힣])월)\s*(?:은|이|는)?\s*" + MONEY + r"\s*(?:정도|쯤)?\s*(?:벌|받|들어)", t):
        u["monthly_income"] = parse_money(m.group(1))
    elif m := re.search(r"(?:월급|월\s*소득|월\s*수입)\s*(?:은|이|는)?\s*" + MONEY, t):
        u["monthly_income"] = parse_money(m.group(1))
    if re.search(r"소득\s*(?:이|은)?\s*없|수입\s*(?:이|은)?\s*없", t):
        u["monthly_income"] = 0
    if re.search(r"무주택|집\s*(?:이|은)?\s*없", t):
        u["is_homeless"] = True
    if re.search(r"세대주\s*(?:가|는|이)?\s*아니|세대원", t):
        u["is_household_head"] = False
    elif re.search(r"세대주", t):
        u["is_household_head"] = True

    # 직전 질문에 대한 짧은 답 처리 (예: "27", "네", "없어요") — 규칙 모드는 한 번에 한 질문만
    for f in pending[:1]:
        if f in u:
            continue
        spec = FIELDS[f]
        if spec["type"] == "int":
            if re.search(r"모르|모름", t):
                continue
            if f in ("household_size", "parent_household_size"):
                if m := re.search(r"(\d+)\s*(?:명|인)?", t):
                    u[f] = int(m.group(1))
                elif re.search(r"혼자", t):
                    u[f] = 1
            elif f == "age":
                if m := re.search(r"(\d{2})", t):
                    u[f] = int(m.group(1))
            else:
                if (m := re.search(MONEY, t)) and re.search(r"\d", t):
                    v = parse_money(m.group(1))
                    if v is not None:
                        u[f] = v
                elif re.fullmatch(r"\s*(?:없어요|없음|없습니다|없어|0|소득\s*없어요)\s*[.!]?\s*", t):
                    u[f] = 0
        elif spec["type"] == "bool":
            if f == "living_with_parents":
                if re.search(r"따로|혼자|자취|독립|아니", t):
                    u[f] = False
                elif re.search(r"같이|함께|네|예|응", t):
                    u[f] = True
            elif f == "is_homeless":  # 질문: '명의로 된 집이 있나요?' → 없다 = 무주택
                if NO.search(t):
                    u[f] = True
                elif YES.search(t):
                    u[f] = False
            else:
                if NO.search(t):
                    u[f] = False
                elif YES.search(t) or re.search(r"예정", t):
                    u[f] = True
        elif spec["type"] == "enum":
            for opt in spec["options"]:
                if opt.replace(" ", "") in t.replace(" ", ""):
                    u[f] = opt
                    break

    unknown = [f for f in pending[:1] if f not in u] if re.search(r"모르|모름|글쎄", t) else []
    wants = bool(re.search(r"결과|판정|보여|알려줘|끝|그만", t))
    return {"updates": u, "unknown_fields": unknown, "wants_result": wants, "facts": []}
