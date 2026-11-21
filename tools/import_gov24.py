"""정부24 '대한민국 공공서비스(혜택) 정보' API → 혜택 JSON 자동 가져오기.

공공데이터포털(data.go.kr) '행정안전부_대한민국 공공서비스 정보'의 활용신청 후 받은 키를
.env 의 DATA_GO_KR_KEY 에 넣고 실행한다 (키는 코드·커밋에 넣지 않는다).

  .venv/bin/python -m tools.import_gov24              # 청년 대상 상위 30개 (조회수 순)
  .venv/bin/python -m tools.import_gov24 --limit 60
  .venv/bin/python -m tools.import_gov24 --dry-run    # 저장하지 않고 고를 목록만 출력

결과: data/benefits_gov24/gov24_<서비스ID>.json (data_status="sample").

변환 원칙 (판정을 지어내지 않기):
- 나이 범위(JA0110~JA0111)만 숫자 조건으로 쓴다.
- 지자체 사업은 시·도 거주를 조건으로 넣는다.
- 소득·가구 등 나머지 지원조건 코드는 '이 대상도 포함'이라는 뜻일 뿐 필수 조건이 아니어서 판정에 쓰지 않는다.
  대신 선정기준 원문을 '직접 확인' 조건으로 넣는다.
- 이미 data/benefits/ 에 손으로 정리한 혜택과 이름이 겹치면 건너뛴다.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.answers import region_from_text  # noqa: E402
from app.schema import Benefit  # noqa: E402

BASE = "https://api.odcloud.kr/api/gov24/v3"
OUT_DIR = ROOT / "data" / "benefits_gov24"
CACHE_DIR = ROOT / ".cache" / "gov24"
YOUTH = (19, 34)

# 서비스분야 → 우리 태그 (INTERESTS로 도달 가능한 태그여야 피드·추천에 나온다)
FIELD_TAGS = {
    "주거·자립": ["주거"], "보육·교육": ["교육"], "고용·창업": ["취업"], "보건·의료": ["건강"],
    "문화·환경": ["문화"], "생활안정": ["현금"], "농림축산어업": ["창업"],
    "임신·출산": ["출산"], "보호·돌봄": ["돌봄"], "행정·안전": ["현금"],
}
NATIONAL_TYPES = {"중앙행정기관", "공공기관"}  # --all: 전국 누구나 신청하는 사업만
# --all: 혜택이 아니라 행정 절차인 것 (면허 갱신·통합 신청 창구 등)은 제외
NOT_BENEFIT = re.compile(r"간소화|통합처리|저공해|탄소중립|적성검사|온라인 교육 서비스")
# 조회수 순위 밖이어도 꼭 넣을 유명 혜택. 정부24에 시·군·구 버전만 있으면 전국 사업으로 바로잡는다.
MUST = ["첫만남이용권 지원", "부모급여 지원", "장애인연금", "통합문화이용권(문화누리카드)", "노인일자리 및 사회활동 지원",
        "아이돌봄 서비스", "산모·신생아 건강관리 지원", "국민연금출산크레딧", "노인맞춤돌봄서비스",
        "저소득층 기저귀·조제분유 지원", "다자녀(세 자녀 이상) 국가장학금"]
NATIONAL_FIX = {"부모급여 지원": "보건복지부"}
# 소관기관유형 중 지역 사업 (소관기관명에서 시·도를 뽑아 거주 조건으로 쓴다)
LOCAL_TYPES = {"시군구", "광역시도", "교육청", "지방공기업", "지방출자_출연기관"}
# 손으로 정리한 20개와 같은 사업 (이름 일부로 판별)
CURATED = ["청년월세", "버팀목", "보증부월세", "청년내일저축", "국민취업지원", "내일배움카드", "국가장학금",
           "K-패스", "케이패스", "모두의카드", "문화예술패스", "마음투자", "청년기본소득", "희망두배",
           "청년미래적금", "주택드림", "예비창업패키지", "전세보증금반환보증", "보증료", "매입임대",
           "국가기술자격", "청년수당"]


def api_key() -> str:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
    key = os.environ.get("DATA_GO_KR_KEY", "").strip()
    if not key:
        sys.exit("DATA_GO_KR_KEY 가 .env 에 없어요. data.go.kr 에서 받은 '일반 인증키(Decoding)'를 넣어주세요.")
    return urllib.parse.unquote(key)  # Encoding 키를 넣어도 이중 인코딩되지 않게


def get(path: str, key: str, cache: bool, **params) -> dict:
    q = {"serviceKey": key, "returnType": "JSON", **params}
    name = re.sub(r"[^\w.-]", "_", path + "_" + "_".join(f"{k}={v}" for k, v in params.items()))
    cf = CACHE_DIR / f"{name}.json"
    if cache and cf.exists():
        return json.loads(cf.read_text(encoding="utf-8"))
    url = f"{BASE}/{path}?{urllib.parse.urlencode(q)}"
    for attempt in range(3):
        try:
            with urllib.request.urlopen(url, timeout=30) as r:
                data = json.loads(r.read().decode("utf-8"))
            break
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                sys.exit(f"API가 {e.code}를 돌려줬어요. 키가 맞는지, 활용신청이 승인됐는지(승인 후 최대 1시간) 확인해주세요.")
            if attempt == 2:
                raise
            time.sleep(2)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cf.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return data


def get_all(path: str, key: str, cache: bool) -> list[dict]:
    rows, page = [], 1
    while True:
        d = get(path, key, cache, page=page, perPage=1000)
        rows += d.get("data", [])
        if page * 1000 >= int(d.get("totalCount", 0)) or not d.get("data"):
            return rows
        page += 1


# ---------- 변환 ----------

def _int(v) -> int | None:
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return None


def age_bounds(cond: dict) -> tuple[int | None, int | None]:
    """JA0110=시작 나이, JA0111=끝 나이. 0 이하·100 이상은 '제한 없음'."""
    lo, hi = _int(cond.get("JA0110")), _int(cond.get("JA0111"))
    lo = lo if lo and lo > 0 else None
    hi = hi if hi is not None and 0 < hi < 100 else None
    return lo, hi


# 청년 본인 대상이 아닌 생애단계 (임신·출산·아동·초중고·노인)
NOT_YOUTH = re.compile(r"임산부|산모|임신|출산|신생아|영유아|아동|유아|초·중·고|초중고|초등|중학생|고교|고등학생|입학|한부모|생리용품|노인|어르신|경로")
# JA0301~0303 예비부모·임산부·출산, JA0317~0319 초·중·고 학생 — 이것만 'Y'면 청년 본인 대상이 아님
LIFE_STAGE = ("JA0301", "JA0302", "JA0303", "JA0317", "JA0318", "JA0319")


def stale(name: str, this_year: int) -> bool:
    """'2024년 ○○ 지원사업'처럼 지난 연도 공고."""
    m = re.match(r"\s*\(?(20\d{2})년?", name)
    return bool(m) and int(m.group(1)) < this_year


def is_youth(svc: dict, cond: dict) -> bool:
    name = svc.get("서비스명", "")
    if NOT_YOUTH.search(name) or stale(name, date.today().year):
        return False
    adult = ("JA0320", "JA0326", "JA0327")  # 대학생·근로자·구직자
    if "청년" not in name and any(cond.get(k) == "Y" for k in LIFE_STAGE) and not any(cond.get(k) == "Y" for k in adult):
        return False
    if "청년" in name or "청년" in (svc.get("지원대상") or "")[:80]:
        return True
    lo, hi = age_bounds(cond)
    return lo is not None and lo >= 15 and hi is not None and hi <= 45


def is_curated(name: str) -> bool:
    n = re.sub(r"\s+", "", name)
    return any(k.replace(" ", "") in n for k in CURATED)


def lines(text: str | None, limit: int = 6, width: int = 160) -> list[str]:
    out = []
    for raw in re.split(r"[\r\n]+", text or ""):
        s = re.sub(r"^[\s○●◦•·\-※▶□■*]+|\s+$", "", raw)
        s = re.sub(r"\s+", " ", s)
        if len(s) >= 4:
            out.append(s if len(s) <= width else s[: width - 1] + "…")
        if len(out) >= limit:
            break
    return out


def criteria_lines(text: str | None, limit: int = 3) -> list[str]:
    """'[우대형]', '1. 일반' 같은 소제목 줄은 다음 줄 앞에 붙이고, 실제 기준 문장만 남긴다."""
    out, head = [], ""
    for s in lines(text, 12):
        if re.fullmatch(r"[\[(<【]?[^\])>】]{1,12}[\])>】:]?", s) and len(s) <= 14:
            head = s.strip("[]()<>【】: ")
            continue
        out.append(f"({head}) {s}" if head else s)
        if len(out) >= limit:
            break
    return out


DATE = r"(20\d{2})[.\-/년 ]+\s*(\d{1,2})[.\-/월 ]+\s*(\d{1,2})"


def period(text: str | None) -> dict:
    t = (text or "").strip()
    if not t or "상시" in t:
        return {"type": "always", "note": t or "상시"}
    ds = re.findall(DATE, t)
    if len(ds) >= 2:
        s, e = ([f"{y}-{int(m):02d}-{int(d):02d}" for y, m, d in ds[:2]])
        return {"type": "window", "start": s, "end": e, "note": lines(t, 1)[0] if lines(t, 1) else None}
    return {"type": "always", "note": (lines(t, 1) or ["공고 확인"])[0]}


CHILD = re.compile(r"부모급여|아동|영아|유아|육아|보육|아이돌봄|출산|기저귀|산모|신생아|임신|난임")
CASH = re.compile(r"장려금|연금|수당|생계|바우처|이용권")


def tags_for(svc: dict) -> list[str]:
    name = svc.get("서비스명", "")
    tags = list(FIELD_TAGS.get(svc.get("서비스분야", ""), ["현금"]))
    if CHILD.search(name) and tags[0] in ("교육", "현금", "취업", "건강"):
        tags = ["육아"] if not re.search(r"출산|산모|신생아|임신|난임", name) else ["출산"]
    elif CASH.search(name) and tags[0] in ("주거", "교육"):
        tags = ["현금"]
    if "창업" in name and "창업" not in tags:
        tags.append("창업")
    if re.search(r"통장|적금|계좌|공제", name) and "자산형성" not in tags:
        tags.insert(0, "자산형성")
    if "자격" in name and "자격증" not in tags:
        tags.append("자격증")
    if svc.get("소관기관유형") in LOCAL_TYPES:
        tags.append("지자체")
    return tags


def convert(svc: dict, cond: dict, detail: dict, today: str) -> dict:
    sid = str(svc["서비스ID"])
    agency = svc.get("소관기관명") or detail.get("소관기관명") or "정부24"
    target = detail.get("지원대상") or svc.get("지원대상")
    criteria = detail.get("선정기준") or svc.get("선정기준")
    conds = []

    lo, hi = age_bounds(cond)
    if hi is not None and hi < 18:
        # 아동 대상 사업: 정부24 연령은 '받는 아이' 나이라 신청하는 보호자 나이로 판정하면 안 된다
        conds.append({"label": f"대상 아동 만 {hi}세 이하 (보호자가 신청)", "kind": "manual",
                      "source_text": f"정부24 지원조건: 대상 연령 {lo or 0}~{hi}세",
                      "how_to_check": "자녀의 생년월일로 만 나이를 확인하세요."})
        lo = hi = None
    if lo or hi:
        c = {"label": f"만 {lo or 0}~{hi}세" if lo and hi else (f"만 {lo}세 이상" if lo else f"만 {hi}세 이하"),
             "kind": "numeric", "field": "age",
             "source_text": f"정부24 지원조건: 대상 연령 {lo or '제한 없음'}~{hi or '제한 없음'}",
             "how_to_check": "주민등록상 생년월일로 신청일 기준 만 나이를 계산하세요."}
        c.update({"op": "between", "min": lo, "max": hi} if lo and hi else
                 ({"op": ">=", "value": lo} if lo else {"op": "<=", "value": hi}))
        conds.append(c)

    kind = svc.get("소관기관유형") or ""
    region = region_from_text(agency) if kind in LOCAL_TYPES else None
    if region:
        conds.append({"label": f"{region} 거주", "kind": "categorical", "field": "region", "expected": [region],
                      "rule_text": f"주민등록상 주소가 {region}이면 충족",
                      "source_text": f"소관기관: {agency}", "how_to_check": "주민등록초본 주소를 확인하세요."})
        if kind == "시군구":  # 시·군·구 단위 사업
            conds.append({"label": f"{agency} 거주", "kind": "manual", "source_text": f"소관기관: {agency}",
                          "how_to_check": "시·군·구까지 일치하는지 주민등록 주소로 확인하세요."})

    for s in criteria_lines(criteria) or criteria_lines(target):
        conds.append({"label": s if len(s) <= 60 else s[:59] + "…", "kind": "manual", "source_text": s,
                      "how_to_check": "정부24 상세 안내의 선정기준을 확인하세요."})
    for i, c in enumerate(conds, 1):
        c["no"] = i

    content = lines(detail.get("지원내용") or svc.get("지원내용"), 3)
    how = lines(detail.get("신청방법") or svc.get("신청방법"), 4)
    docs = lines(detail.get("구비서류"), 5, 80)
    detail_url = svc.get("상세조회URL") or f"https://www.gov.kr/portal/rcvfvrSvc/dtlEx/{sid}"
    apply_url = detail.get("온라인신청사이트URL") or detail_url
    if not str(apply_url).startswith("http"):
        apply_url = detail_url

    b = {
        "id": f"gov24_{re.sub(r'[^0-9A-Za-z]', '', sid)}",
        "name": svc.get("서비스명", "").strip(),
        "agency": agency,
        "summary": (lines(svc.get("서비스목적요약") or detail.get("서비스목적"), 1, 120) or [svc.get("서비스명", "")])[0],
        "tags": tags_for(svc),
        "recipient": {"who": "본인", "payment": " · ".join(x for x in (svc.get("지원유형") or "지원").split("||") if x),
                      "amount": " / ".join(content) or "정부24 상세 안내 참고",
                      "how_received": (how or ["정부24 상세 안내 참고"])[0]},
        "conditions": conds,
        "input_fields": [],
        "documents": [{"name": d, "issuer": "안내 참고"} for d in docs if d not in ("없음", "해당없음")],
        "steps": how or ["정부24 상세 안내에서 신청 방법을 확인하세요."],
        "apply_url": apply_url,
        "apply_site": detail.get("접수기관명") or svc.get("접수기관") or "정부24",
        "period": period(detail.get("신청기한") or svc.get("신청기한")),
        "alternatives": [],
        "source": f"정부24 대한민국 공공서비스 정보 (서비스ID {sid})",
        "source_urls": [detail_url if str(detail_url).startswith("https://") else f"https://www.gov.kr/portal/rcvfvrSvc/dtlEx/{sid}"],
        "checked_at": today,
        "data_status": "sample",
    }
    return Benefit.model_validate(b).model_dump(exclude_none=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--limit", type=int, default=30)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-cache", action="store_true", help="저장해둔 응답 대신 새로 받기")
    ap.add_argument("--all", action="store_true", help="청년 한정 없이 전국 단위 인기 혜택 (임신·출산·육아·어르신·저소득 등)")
    a = ap.parse_args()
    key, cache = api_key(), not a.no_cache

    print("서비스 목록 받는 중…")
    services = get_all("serviceList", key, cache)
    print(f"  {len(services)}개")
    conds = {str(c["서비스ID"]): c for c in get_all("supportConditions", key, cache)}

    existing = {f.stem for f in OUT_DIR.glob("*.json")}  # 이미 가져온 혜택은 다시 고르지 않음

    def wanted(s):
        who = s.get("사용자구분") or "개인"
        if not ("개인" in who or "가구" in who) or is_curated(s.get("서비스명", "")):
            return False
        if f"gov24_{re.sub(r'[^0-9A-Za-z]', '', str(s['서비스ID']))}" in existing:
            return False
        if a.all:  # 전국 단위 · 지난 연도 공고 제외 · 개인이 받는 분야만 · 행정 절차 제외
            return (s.get("소관기관유형") in NATIONAL_TYPES and not stale(s.get("서비스명", ""), date.today().year)
                    and s.get("서비스분야") in FIELD_TAGS and s.get("서비스분야") != "농림축산어업"
                    and not NOT_BENEFIT.search(s.get("서비스명", "")))
        return is_youth(s, conds.get(str(s["서비스ID"]), {}))

    picked = [s for s in services if wanted(s)]
    picked.sort(key=lambda s: -(_int(s.get("조회수")) or 0))
    picked = picked[: a.limit]
    if a.all:  # 꼭 넣을 혜택: 전국 버전 우선, 없으면 시·군·구 버전을 전국 사업으로 바로잡아서
        have = {s["서비스명"] for s in picked}
        for name in MUST:
            if name in have:
                continue
            cands = sorted((s for s in services if s["서비스명"] == name),
                           key=lambda s: (s.get("소관기관유형") not in NATIONAL_TYPES, -(_int(s.get("조회수")) or 0)))
            if not cands or f"gov24_{re.sub(r'[^0-9A-Za-z]', '', str(cands[0]['서비스ID']))}" in existing:
                continue
            s = dict(cands[0])
            if name in NATIONAL_FIX:
                s.update(소관기관명=NATIONAL_FIX[name], 소관기관유형="중앙행정기관")
            picked.append(s)
    print(f"{'전국 인기' if a.all else '청년 대상'} {len(picked)}개 선택 (조회수 순)")

    if a.dry_run:
        for s in picked:
            print(f"  {s.get('조회수', ''):>8}  {s['서비스명']}  · {s.get('소관기관명', '')}")
        return

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    today = date.today().isoformat()
    ok = 0
    for s in picked:
        sid = str(s["서비스ID"])
        d = get("serviceDetail", key, cache, **{"cond[서비스ID::EQ]": sid}).get("data") or [{}]
        try:
            b = convert(s, conds.get(sid, {}), d[0], today)
        except Exception as e:  # 한 건이 이상해도 나머지는 계속
            print(f"  건너뜀 {s.get('서비스명')}: {e}")
            continue
        (OUT_DIR / f"{b['id']}.json").write_text(json.dumps(b, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        ok += 1
    print(f"{ok}개 저장 → {OUT_DIR.relative_to(ROOT)}/")


if __name__ == "__main__":
    main()
