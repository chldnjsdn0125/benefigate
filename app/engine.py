"""조건 순차 판정 엔진.

- 연속형(numeric): Python 조건문으로 비교 (나이·소득·보증금 등)
- 범주형(categorical)/수동(manual): LLM 판정 결과가 있으면 사용, 없으면 규칙 기반(값 일치) 판정
- 값이 None이면 MISSING → 역질문 대상
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from .fields import (ALL_INTERESTS, BASIC_FIELDS, DERIVED, FIELD_ORDER, FIELDS, INTERESTS, UNKNOWN, base_deps,
                     field_label, field_unit, median_income, normalize, resolve)
from .schema import Benefit, Condition

PASS, FAIL, CHECK, MISSING = "PASS", "FAIL", "CHECK_REQUIRED", "MISSING"

# 말투 가이드: 판정 코드 → 사용자 표시 문구 (docs/tone_guide.md)
VERDICT_TEXT = {PASS: "충족", FAIL: "미충족", CHECK: "확인 필요", MISSING: "정보 필요"}
CONFIRMED_TEXT = "충족 (직접 확인)"
OVERALL_TEXT = {PASS: "신청 조건 충족", CHECK: "추가 자격 확인 필요", FAIL: "신청 조건 불충족", MISSING: "정보가 더 필요해요"}

DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "benefits"
# tools/import_gov24.py 로 정부24에서 자동으로 가져온 혜택 (BENEFIT_GOV24=0 이면 끔)
GOV24_DIR = DATA_DIR.parent / "benefits_gov24"


def load_benefits() -> dict[str, Benefit]:
    out = {}
    files = sorted(DATA_DIR.glob("*.json"))
    if os.environ.get("BENEFIT_GOV24", "1") != "0":
        files += sorted(GOV24_DIR.glob("*.json"))
    for f in files:
        b = Benefit.model_validate(json.loads(f.read_text(encoding="utf-8")))
        out[b.id] = b
    return out


# ---------- 표시용 포맷 ----------

def fmt_money(v: float) -> str:
    v = round(v)
    if v >= 10000:
        eok, man = divmod(v, 10000)
        return f"{eok}억" + (f" {man:,}만원" if man else "원")
    return f"{v:,}만원"


def fmt(field: str, v) -> str:
    if v == UNKNOWN:
        return "모름"
    if isinstance(v, list):
        return ", ".join(map(str, v))
    if isinstance(v, tuple):  # 소득 구간으로 계산한 값 (하한, 상한)
        return f"{fmt(field, v[0])} ~ {fmt(field, v[1])}"
    if isinstance(v, bool):
        return {"living_with_parents": ("함께 거주", "따로 거주"), "is_homeless": ("무주택", "주택 보유"),
                "is_household_head": ("세대주", "세대원")}.get(field, ("예", "아니오"))[0 if v else 1]
    unit = field_unit(field)
    if unit == "만원":
        return fmt_money(v)
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return f"{v}{unit}"


def criterion(c: Condition) -> str:
    f = c.field or ""
    if c.op == "between":
        return f"{fmt(f, c.min)} ~ {fmt(f, c.max)}"
    if c.op in ("<=", "<", ">=", ">"):
        word = {"<=": "이하", "<": "미만", ">=": "이상", ">": "초과"}[c.op]
        return f"{fmt(f, c.value)} {word}"
    return c.label


def calc_detail(field: str, p: dict) -> str:
    """소득 % 같은 파생값은 계산 과정을 보여줘 '왜'를 설명한다."""
    try:
        if field == "youth_income_pct":
            return f"월 {fmt_money(p['monthly_income'])} ÷ {p['household_size']}인 기준중위소득 {median_income(p['household_size'])}만원"
        if field == "parent_income_pct" or (field == "family_income_pct" and p.get("living_with_parents")):
            tot = p["parent_monthly_income"] + p["monthly_income"]
            return f"원가구 월 {fmt_money(tot)} ÷ {p['parent_household_size']}인 기준중위소득 {median_income(p['parent_household_size'])}만원"
        if field == "family_income_pct":
            return calc_detail("youth_income_pct", p)
        if field == "annual_income":
            return "월 소득 × 12로 추정"
    except (KeyError, TypeError):
        pass
    return ""


# ---------- 조건 판정 ----------

def _missing(d: str, p: dict) -> bool:
    """아직 답하지 않은 칸인지 (소득을 구간으로 답했으면 소득은 답한 것으로 본다)."""
    return p.get(d) is None and not (d == "monthly_income" and p.get("monthly_income_range"))


def _numeric(c: Condition, v: float) -> tuple[str, bool]:
    """(verdict, near_boundary)"""
    if c.op == "between":
        ok = c.min <= v <= c.max
        bounds = [c.min, c.max]
    else:
        t = c.value
        ok = {"<=": v <= t, "<": v < t, ">=": v >= t, ">": v > t}[c.op]
        bounds = [t]
    near = bool(c.margin_pct) and any(abs(v - b) <= abs(b) * c.margin_pct / 100 for b in bounds if b)
    return (PASS if ok else FAIL), near


def evaluate_condition(c: Condition, p: dict, judgment: dict | None = None, final: bool = False) -> dict:
    base = {"no": c.no, "label": c.label, "kind": c.kind, "source_text": c.source_text,
            "how_to_check": c.how_to_check, "user_value": None}

    def res(verdict, reason):
        return {**base, "verdict": verdict, "verdict_text": VERDICT_TEXT[verdict], "reason": reason}

    if c.kind == "manual":
        if judgment:
            return res(judgment["verdict"], judgment["reason"])
        return res(CHECK, "서비스가 대신 판단할 수 없는 조건이라 직접 확인이 필요해요.")

    v = resolve(c.field, p)
    if v is not None:
        base["user_value"] = fmt(c.field, v)
    if v is None:
        missing = [field_label(d) for d in base_deps(c.field, p) if _missing(d, p)]
        if final:  # '지금까지 정보로 판정' — 빈칸은 탈락이 아니라 확인 필요
            return res(CHECK, f"{', '.join(missing)} 정보를 아직 입력하지 않아 판정을 보류했어요.\n아래 방법으로 확인해주세요.")
        return res(MISSING, f"판정하려면 {', '.join(missing)} 정보가 필요해요.")
    if v == UNKNOWN:
        return res(CHECK, f"{field_label(c.field)}을(를) 모르신다고 하셔서 판정을 보류했어요.\n아래 방법으로 확인해주세요.")

    if c.kind == "categorical":
        if judgment:  # LLM 판정 (범주형)
            return res(judgment["verdict"], judgment["reason"])
        shown = fmt(c.field, v)
        if isinstance(v, list):  # 복수 선택(현재 활동 등): 하나라도 맞으면 충족
            if set(v) & set(c.expected or []):
                return res(PASS, f"입력하신 정보({shown}) 기준으로 충족해요.")
            if set(v) & set(c.check_values or []):
                return res(CHECK, f"입력하신 상태({shown})는 세부 상황에 따라 달라져서 확인이 필요해요.")
            return res(FAIL, f"입력하신 정보({shown})로는 이 조건에 맞지 않아요.")
        sval = str(v).lower() if isinstance(v, bool) else str(v)
        if c.check_values and sval in c.check_values:
            return res(CHECK, f"입력하신 상태({shown})는 세부 상황에 따라 달라져서 확인이 필요해요.")
        if sval in (c.expected or []):
            return res(PASS, f"입력하신 정보({shown}) 기준으로 충족해요.")
        return res(FAIL, f"입력하신 정보({shown})로는 이 조건에 맞지 않아요.")

    if isinstance(v, tuple):  # 소득을 구간으로 답한 경우: 구간 양 끝 모두로 판정
        lo_v, _ = _numeric(c, float(v[0]))
        hi_v, _ = _numeric(c, float(v[1]))
        lines = [f"{field_label(c.field)}: {fmt(c.field, v)} (소득 구간으로 계산)"]
        if detail := calc_detail(c.field, p):
            lines.append(f"계산: {detail}")
        if lo_v == hi_v:
            lines.append(f"기준: {criterion(c)} → 구간 전체가 {'맞아요' if lo_v == PASS else '벗어나요'}")
            return res(lo_v, "\n".join(lines))
        lines.append(f"기준: {criterion(c)} → 구간이 기준에 걸쳐 있어요")
        lines.append("정확한 월 소득을 알려주시면 다시 판정할게요.")
        return res(CHECK, "\n".join(lines))

    verdict, near = _numeric(c, float(v))
    # 한 줄에 하나씩: 내 값 / 계산 과정 / 기준 → 결과
    lines = [f"{field_label(c.field)}: {fmt(c.field, v)}"]
    if detail := calc_detail(c.field, p):
        lines.append(f"계산: {detail}")
    crit = criterion(c)
    if near:
        lines.append(f"기준: {crit} → 아주 가까워요")
        lines.append("공식 산정 방식에 따라 결과가 달라질 수 있어 확인이 필요해요.")
        return res(CHECK, "\n".join(lines))
    lines.append(f"기준: {crit} → {'맞아요' if verdict == PASS else '벗어나요'}")
    return res(verdict, "\n".join(lines))


def overall_of(verdicts: list[str]) -> str:
    if FAIL in verdicts:
        return FAIL
    if MISSING in verdicts:
        return MISSING
    if CHECK in verdicts:
        return CHECK
    return PASS


def overall_reason(overall: str, results: list[dict]) -> str:
    """종합 결과 문장 — 어느 조건에서 막혔는지 이름으로 말한다. 조건은 한 줄에 하나씩."""
    def names(v):
        return "\n".join(f"• {r['no']}번 {r['label']}" for r in results if r["verdict"] == v)
    if overall == FAIL:
        return f"아래 조건을 충족하지 않아 받기 어려워요.\n{names(FAIL)}"
    if overall == CHECK:
        n = sum(r["verdict"] == CHECK for r in results)
        return f"아래 {n}개만 직접 확인하면 신청할 수 있어요.\n{names(CHECK)}"
    if overall == MISSING:
        return "판정에 필요한 정보가 아직 부족해요.\n대화창에서 질문에 답해주세요."
    return "모든 조건을 충족해요.\n아래 순서대로 신청하면 돼요."


def evaluate_benefit(b: Benefit, p: dict, judgments: dict | None = None, all_benefits: dict | None = None,
                     final: bool = False, confirmed: set | None = None) -> dict:
    judgments = judgments or {}
    confirmed = confirmed or set()
    results = [evaluate_condition(c, p, judgments.get(f"{b.id}:{c.no}"), final) for c in b.conditions]
    for r in results:
        r["confirmed"] = False
        # 사용자가 '확인 완료'를 누른 '확인 필요' 조건 → 충족(직접 확인)으로 반영
        if r["verdict"] == CHECK and f"{b.id}:{r['no']}" in confirmed:
            r.update(verdict=PASS, verdict_text=CONFIRMED_TEXT, confirmed=True,
                     reason="안내한 방법으로 직접 확인하셨어요. 서류상으로도 충족하는지 신청 시 한 번 더 확인돼요.")
    overall = overall_of([r["verdict"] for r in results])
    failed = {r["no"] for r in results if r["verdict"] == FAIL}
    passed = sum(r["verdict"] == PASS for r in results)
    alts = []
    for a in b.alternatives:
        if failed & set(a.when_fail):
            alt = {"text": a.text, "benefit_id": a.benefit_id, "name": None, "conditions": a.when_fail}
            if a.benefit_id and all_benefits and a.benefit_id in all_benefits:
                alt["name"] = all_benefits[a.benefit_id].name
            alts.append(alt)
    missing = []
    for c in b.conditions:
        if c.field and resolve(c.field, p) is None:
            missing += [d for d in base_deps(c.field, p) if _missing(d, p)]
    return {
        "id": b.id, "name": b.name, "agency": b.agency, "summary": b.summary, "tags": b.tags,
        "recipient": b.recipient.model_dump(), "overall": overall, "overall_text": OVERALL_TEXT[overall],
        "overall_reason": overall_reason(overall, results),
        "score": f"{passed}/{len(results)}", "results": results,
        "check_items": [r for r in results if r["verdict"] == CHECK] if overall != FAIL else [],
        "alternatives": alts, "missing_fields": sorted(set(missing), key=FIELD_ORDER.index),
        "input_fields": b.input_fields, "documents": [d.model_dump() for d in b.documents],
        "steps": b.steps, "apply_url": b.apply_url, "apply_site": b.apply_site,
        "period": b.period.model_dump(), "source": b.source, "data_status": b.data_status,
        "source_urls": b.source_urls, "checked_at": b.checked_at,
    }


RANK = {PASS: 0, CHECK: 1, MISSING: 2, FAIL: 3}


def evaluate_all(benefits: dict[str, Benefit], profile: dict, judgments: dict | None = None,
                 final: bool = False, confirmed: set | None = None) -> list[dict]:
    p = normalize(profile)
    evs = [evaluate_benefit(b, p, judgments, benefits, final, confirmed) for b in benefits.values()]
    return sorted(evs, key=lambda e: (RANK[e["overall"]], -int(e["score"].split("/")[0])))


def interest_tags(p: dict) -> set[str] | None:
    """관심 혜택(Q7) → 혜택 태그 집합. None = 전체(모든 혜택 추천받기·미선택·건너뛰기)."""
    sel = p.get("interests")
    if not isinstance(sel, list) or not sel or ALL_INTERESTS in sel:
        return None
    return {t for i in sel for t in INTERESTS.get(i, [])}


def is_interested(e: dict, p: dict) -> bool:
    tags = interest_tags(p)
    return tags is None or bool(tags & set(e["tags"]))


def next_questions(evals: list[dict], profile: dict | None = None, limit: int = 1) -> list[str]:
    """다음 질문 (한 번에 하나).
    1) 공통 기본정보 Q1~Q7을 순서대로 (이미 답한 건 건너뜀)
    2) 그다음엔 관심 분야 혜택이 판정에 필요로 하는 빈칸만 — 활동 상태별 분기 질문은 해당 활동일 때만
    """
    p = normalize(profile or {})
    if evals and all(e["overall"] == FAIL for e in evals):
        return []  # 모든 혜택이 이미 탈락이면 더 물을 이유가 없음
    for f in BASIC_FIELDS:
        if p.get(f) is None and not (f == "monthly_income" and p.get("monthly_income_range")):
            return [f]
    acts = set(p.get("activities") or []) if isinstance(p.get("activities"), list) else set()
    need = set()
    for e in evals:
        if e["overall"] != FAIL and is_interested(e, p):
            need |= set(e["missing_fields"])
    need = {f for f in need if not FIELDS[f].get("when") or acts & set(FIELDS[f]["when"])}
    return sorted(need, key=FIELD_ORDER.index)[:limit]


def judgeable_conditions(benefits: dict[str, Benefit], evals: list[dict]) -> list[dict]:
    """LLM에게 보낼 범주형/수동 조건 (탈락하지 않은 혜택만)."""
    alive = {e["id"] for e in evals if e["overall"] != FAIL}
    out = []
    for b in benefits.values():
        if b.id not in alive:
            continue
        for c in b.conditions:
            if c.kind in ("categorical", "manual"):
                out.append({"key": f"{b.id}:{c.no}", "benefit": b.name, "condition": c.label,
                            "rule": c.rule_text or c.label, "field": c.field})
    return out


__all__ = ["load_benefits", "evaluate_all", "next_questions", "judgeable_conditions", "fmt",
           "PASS", "FAIL", "CHECK", "MISSING", "DERIVED"]
