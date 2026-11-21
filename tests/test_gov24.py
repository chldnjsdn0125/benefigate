"""정부24 가져오기 변환: 나이·지역만 판정 조건, 나머지는 직접 확인으로."""
from app.engine import PASS, FAIL, evaluate_all
from app.schema import Benefit
from tools.import_gov24 import convert, is_curated, is_youth, period

SVC = {"서비스ID": "000000465790", "서비스명": "청년 구직활동 지원금", "소관기관명": "부산광역시 해운대구",
       "소관기관유형": "시군구", "서비스분야": "고용·창업", "지원유형": "현금", "조회수": "1234",
       "상세조회URL": "https://www.gov.kr/portal/rcvfvrSvc/dtlEx/000000465790", "사용자구분": "개인"}
COND = {"서비스ID": "000000465790", "JA0110": "19", "JA0111": "39", "JA0201": "Y"}
DETAIL = {"지원대상": "○ 해운대구 거주 미취업 청년", "선정기준": "○ 기준중위소득 150% 이하\n- 졸업 후 2년 이내",
          "지원내용": "월 50만원 × 6개월", "신청방법": "온라인 신청\n구청 방문", "신청기한": "2026.03.02 ~ 2026.12.31",
          "구비서류": "주민등록초본\n졸업증명서"}


def test_convert_uses_only_age_and_region_for_judgment():
    b = Benefit.model_validate(convert(SVC, COND, DETAIL, "2026-11-21"))
    kinds = [(c.kind, c.field) for c in b.conditions]
    assert kinds[:2] == [("numeric", "age"), ("categorical", "region")]
    assert all(k == "manual" for k, _ in kinds[2:])                  # 소득 코드(JA0201)는 판정에 안 씀
    assert "기준중위소득 150% 이하" in [c.label for c in b.conditions]
    assert b.tags[0] == "취업" and "지자체" in b.tags
    assert b.period.type == "window" and b.period.end == "2026-12-31"
    assert b.source_urls == [SVC["상세조회URL"]]

    ev = {e["id"]: e for e in evaluate_all({b.id: b}, {"age": 26, "region": "서울"})}[b.id]
    assert ev["results"][0]["verdict"] == PASS and ev["results"][1]["verdict"] == FAIL


def test_filters():
    assert is_youth({"서비스명": "구직 활동 지원"}, {"JA0110": "19", "JA0111": "34"})
    assert not is_youth({"서비스명": "임산부 교통비"}, {"JA0110": "18", "JA0111": "44"})
    assert not is_youth({"서비스명": "2024년 주택 이자 지원"}, {"JA0110": "19", "JA0111": "39"})
    assert not is_youth({"서비스명": "기초연금"}, {"JA0110": "65", "JA0111": "120"})
    assert is_curated("청년월세 한시 특별지원") and not is_curated("청년 구직활동 지원금")
    assert period("상시신청")["type"] == "always"


def test_saved_gov24_files_are_valid_and_reachable():
    import json
    from pathlib import Path
    from app.fields import INTERESTS
    reachable = {t for tags in INTERESTS.values() for t in tags}
    for f in sorted((Path(__file__).resolve().parent.parent / "data" / "benefits_gov24").glob("*.json")):
        b = Benefit.model_validate(json.loads(f.read_text(encoding="utf-8")))
        assert b.source_urls and b.conditions, b.id
        assert set(b.tags) & reachable, b.id
        assert all(c.kind == "manual" or c.field in ("age", "region") for c in b.conditions), b.id
