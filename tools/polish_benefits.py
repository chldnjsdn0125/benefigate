"""자동 수집한 혜택(data/benefits_gov24/)의 긴 원문을 사람이 읽기 쉬운 짧은 문구로 다듬는다.

  .venv/bin/python -m tools.polish_benefits            # 아직 안 다듬은 것만
  .venv/bin/python -m tools.polish_benefits --force    # 전부 다시

원칙: 원문에 있는 내용만 짧게 바꿔 쓴다. AI가 원문에 없는 숫자를 쓰면 그 항목은 버리고 원문을 잘라 쓴다.
판정 조건(숫자·지역)과 원문 근거(source_text)는 건드리지 않고, 화면에 보이는 문구만 바꾼다.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app import gemini  # noqa: E402
from app.schema import Benefit  # noqa: E402

DIR = ROOT / "data" / "benefits_gov24"


class Copy(BaseModel):
    summary: str = Field(description="무엇을 해주는 혜택인지 쉬운 해요체 1~2문장, 70자 이내")
    amount: str = Field(description="받는 것의 핵심 한 줄, 25자 이내. 예: '월 최대 100만원', '첫째 200만원 바우처'. 금액이 없으면 혜택 형태. 예: '1:1 취업 상담·일자리 알선'")
    amount_note: str = Field("", description="금액의 중요한 조건 한 줄, 30자 이내. 없으면 빈 문자열")
    period: str = Field(description="신청 시기 한 줄, 25자 이내. 예: '상시 신청', '고용센터별 일정 확인'")
    how_received: str = Field(description="어떻게 받는지 한 줄, 40자 이내")
    steps: list[str] = Field(description="신청 순서 2~4단계, 각 35자 이내, 해요체")
    condition_labels: list[str] = Field(description="입력으로 준 '직접 확인 조건'마다 하나씩, 같은 순서·같은 개수, 각 30자 이내 요약")


SYSTEM = """너는 정부 혜택 안내문을 청년·시민이 한눈에 이해하도록 짧게 고쳐 쓰는 편집자다.
규칙:
- 반드시 주어진 원문에 있는 사실만 쓴다. 원문에 없는 금액·기간·대상·숫자를 만들지 않는다.
- 행정 용어는 쉬운 말로 바꾸고, 해요체로 쓴다. 'ㅇ', '○', '/' 같은 기호와 괄호 남발을 없앤다.
- 글자 수 제한을 지킨다. 길면 핵심만 남긴다.
- condition_labels는 입력 조건 개수와 정확히 같게 만든다."""

NUM = re.compile(r"\d[\d,.]*")


def _nums(t: str) -> set[str]:
    return {n.replace(",", "").rstrip(".") for n in NUM.findall(t or "")}


def _cut(t: str, n: int) -> str:
    t = re.sub(r"\s+", " ", re.sub(r"[ㅇ○●◦•·※▶□■]\s*", "", t or "")).strip(" /")
    return t if len(t) <= n else t[: n - 1] + "…"


def polish(path: Path, force: bool) -> str:
    d = json.loads(path.read_text(encoding="utf-8"))
    if d.get("polished") and not force:
        return "skip"
    manual = [c for c in d["conditions"] if c["kind"] == "manual"]
    r = d["recipient"]
    raw = "\n".join([d["name"], d["summary"], r["amount"], r["how_received"], d["period"].get("note") or "",
                     *d["steps"], *[c["source_text"] for c in d["conditions"]]])
    user = json.dumps({"혜택명": d["name"], "기관": d["agency"], "설명": d["summary"], "지원내용": r["amount"],
                       "받는 방법": r["how_received"], "신청기한": d["period"].get("note"), "신청방법": d["steps"],
                       "직접 확인 조건": [c["source_text"] for c in manual]}, ensure_ascii=False)
    for attempt in range(4):  # 무료 사용량은 분당 한도라 잠깐 쉬면 풀린다
        try:
            out = gemini.generate(SYSTEM, [user], Copy, temperature=0.1, timeout_s=30)
            break
        except Exception:  # noqa: BLE001
            if attempt == 3:
                raise
            time.sleep(20)
    digits = re.sub(r"[^\d]", " ", raw.replace(",", ""))  # '349,700원' → '349700'

    def ok(t: str) -> bool:  # 원문에 없는 숫자가 있으면 쓰지 않는다 ('34만 9,700원'처럼 단위만 바꾼 건 허용)
        return bool(t) and all(n.replace(".", "") in digits.replace(".", "") or n in raw for n in _nums(t))

    d["summary"] = out.summary if ok(out.summary) else _cut(d["summary"], 70)
    amount = out.amount if ok(out.amount) else _cut(r["amount"], 25)
    note = out.amount_note if out.amount_note and ok(out.amount_note) else ""
    r["amount"] = f"{amount} ({note})" if note else amount
    r["payment"] = " · ".join(x.strip() for x in re.split(r"\|\|", r["payment"]) if x.strip())
    r["how_received"] = out.how_received if ok(out.how_received) else _cut(r["how_received"], 40)
    period = out.period if ok(out.period) else _cut(d["period"].get("note") or "공고 확인", 25)
    d["period"]["note"] = period
    steps = [s for s in out.steps if ok(s)][:4]
    if len(steps) >= 2:
        d["steps"] = steps
    if len(out.condition_labels) == len(manual):
        for c, label in zip(manual, out.condition_labels):
            if ok(label):
                c["label"] = label  # source_text(원문 근거)는 그대로
    # 같은 문구의 조건은 하나만 (원문 근거는 첫 번째 것)
    seen, conds = set(), []
    for c in d["conditions"]:
        key = re.sub(r"\s+", "", c["label"])
        if key in seen:
            continue
        seen.add(key); conds.append(c)
    for i, c in enumerate(conds, 1):
        c["no"] = i
    d["conditions"] = conds
    d["polished"] = True
    Benefit.model_validate(d)
    path.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return "ok"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--workers", type=int, default=2, help="동시 요청 수 (무료 사용량 한도에 걸리면 줄이기)")
    a = ap.parse_args()
    files = sorted(DIR.glob("*.json"))

    def run(f):
        try:
            return f.stem, polish(f, a.force)
        except Exception as e:  # noqa: BLE001 — 한 건 실패해도 나머지는 계속 (다음 실행 때 재시도)
            return f.stem, f"fail: {str(e)[:80]}"

    with ThreadPoolExecutor(a.workers) as ex:
        res = list(ex.map(run, files))
    done = sum(1 for _, r in res if r == "ok")
    fails = [(n, r) for n, r in res if r.startswith("fail")]
    print(f"다듬음 {done} · 건너뜀 {sum(1 for _, r in res if r == 'skip')} · 실패 {len(fails)}")
    for n, r in fails[:10]:
        print(" ", n, r)


if __name__ == "__main__":
    main()
