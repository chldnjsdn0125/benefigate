"""혜택 데이터 품질: 공식 출처 · 조건 필드 · 선택지 값이 엔진과 맞는지."""
from app.engine import load_benefits
from app.fields import DERIVED, FIELDS

B = load_benefits()


def test_twenty_benefits_with_official_sources():
    assert len(B) >= 20
    for b in B.values():
        assert b.source_urls and all(u.startswith("https://") for u in b.source_urls), b.id
        assert b.checked_at, b.id


def test_condition_fields_exist_and_expected_values_are_answerable():
    for b in B.values():
        for c in b.conditions:
            if c.kind == "manual":
                continue
            assert c.field in FIELDS or c.field in DERIVED, (b.id, c.field)
            spec = FIELDS.get(c.field, {})
            if c.kind == "categorical" and spec.get("type") in ("enum", "multi"):
                # 사용자가 실제로 고를 수 있는 값이어야 충족/미충족 판정이 가능
                assert set(c.expected) <= set(spec["options"]), (b.id, c.field, c.expected)


def test_every_benefit_has_a_tag_reachable_from_interests():
    from app.fields import INTERESTS
    reachable = {t for tags in INTERESTS.values() for t in tags}
    for b in B.values():
        assert set(b.tags) & reachable, b.id
