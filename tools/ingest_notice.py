"""공고문 → 혜택 JSON 변환기.

사용법:
  .venv/bin/python -m tools.ingest_notice 공고문.pdf  --id youth_xxx
  .venv/bin/python -m tools.ingest_notice 공고문.hwpx --id youth_xxx
  .venv/bin/python -m tools.ingest_notice 공고.png    --id youth_xxx   (이미지는 Gemini가 직접 읽음)
  .venv/bin/python -m tools.ingest_notice 공고문.pdf  --id youth_xxx --native   (PDF를 텍스트 추출 없이 Gemini에 그대로 전달 — 표가 많을 때 권장)

결과는 data/benefits/<id>.json 으로 저장되고 data_status="sample" 로 표시된다.
사람이 원문과 대조해 검수한 뒤 "verified" 로 바꾸는 것을 전제로 한다.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.fields import DERIVED, FIELDS  # noqa: E402
from app import gemini  # noqa: E402
from app.schema import Benefit  # noqa: E402

# 공고 변환은 정확도가 중요해서 서비스용과 따로 지정 가능 (기본은 서비스와 같은 모델)
MODEL = __import__("os").environ.get("INGEST_MODEL", gemini.MODEL)


def text_from_pdf(path: Path) -> str:
    import pdfplumber

    out = []
    with pdfplumber.open(path) as pdf:
        for i, page in enumerate(pdf.pages, 1):
            out.append(f"\n--- {i}쪽 ---\n{page.extract_text() or ''}")
            for t in page.extract_tables():
                out.append("[표]\n" + "\n".join(" | ".join(c or "" for c in row) for row in t))
    return "\n".join(out)


def text_from_hwpx(path: Path) -> str:
    """HWPX는 ZIP 안의 Contents/section*.xml (OWPML). 문단(<hp:p>) 단위로 텍스트를 모은다.
    구형 .hwp(바이너리)는 pyhwp의 `hwp5txt` 로 먼저 텍스트 변환 후 .txt로 넣으면 된다."""
    out = []
    with zipfile.ZipFile(path) as z:
        sections = sorted(n for n in z.namelist() if re.match(r"Contents/section\d+\.xml", n))
        for name in sections:
            root = ElementTree.fromstring(z.read(name))
            for p in root.iter():
                if p.tag.endswith("}p"):
                    line = "".join(t.text or "" for t in p.iter() if t.tag.endswith("}t"))
                    if line.strip():
                        out.append(line)
    return "\n".join(out)


def text_from_html(path: Path) -> str:
    raw = path.read_text(encoding="utf-8", errors="ignore")
    try:
        from bs4 import BeautifulSoup

        return BeautifulSoup(raw, "html.parser").get_text("\n", strip=True)
    except ImportError:
        return re.sub(r"<[^>]+>", " ", raw)


def build_content(path: Path, native: bool) -> list:
    """Gemini에 보낼 내용: 이미지·PDF(native)는 파일 그대로, 나머지는 텍스트로 추출."""
    ext = path.suffix.lower()
    if ext in (".png", ".jpg", ".jpeg", ".webp", ".gif"):
        media = {"jpg": "jpeg"}.get(ext[1:], ext[1:])
        return [gemini.image_part(path.read_bytes(), f"image/{media}")]
    if ext == ".pdf" and native:
        return [gemini.image_part(path.read_bytes(), "application/pdf")]
    if ext == ".pdf":
        text = text_from_pdf(path)
    elif ext == ".hwpx":
        text = text_from_hwpx(path)
    elif ext in (".html", ".htm"):
        text = text_from_html(path)
    else:
        text = path.read_text(encoding="utf-8", errors="ignore")
    return [f"<notice>\n{text}\n</notice>"]


def field_catalog() -> str:
    lines = [f"- {k}: {v['label']} ({v.get('unit') or v['type']})" for k, v in FIELDS.items()]
    lines += [f"- {k}: {v['label']} ({v['unit']}, 파생값)" for k, v in DERIVED.items()]
    return "\n".join(lines)


SYSTEM = f"""너는 한국 정부 혜택 공고문을 구조화 JSON으로 바꾸는 담당자야.
규칙:
1. conditions는 공고문에 나온 자격 요건을 공고문 순서대로 번호(no)를 매겨. source_text에는 해당 조건의 공고문 문장을 고치지 말고 그대로 옮겨.
2. 숫자로 비교 가능한 조건(나이, 소득, 보증금, 재산 등)은 kind="numeric". 금액은 만원 단위, 소득 기준은 기준중위소득 %로 value에 넣어.
3. 거주 형태·취업 상태처럼 값이 범주인 조건은 kind="categorical", expected와 rule_text를 채워. bool 필드의 expected는 ["true"] 또는 ["false"].
4. 아래 필드 목록으로 표현할 수 없는 조건은 kind="manual"로 두고 how_to_check에 사용자가 직접 확인하는 방법(발급처 포함)을 적어.
5. 소득처럼 사용자가 어림잡아 답하는 값은 margin_pct(3~8)를 넣어.
6. recipient에는 실제로 돈/혜택을 받는 사람과 지급 방식(현금·대출·바우처 등, 대출이면 누구 계좌로 가는지)을 명확히 적어.
7. documents에는 서류별 발급처(정부24, 홈택스, 은행 앱 등)를 적어. steps는 공식 신청 사이트 기준 1단계부터.
8. 공고문에 없는 내용은 지어내지 말고 비워 두거나 '공고문 확인 필요'라고 적어.

사용 가능한 field 키:
{field_catalog()}"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("file", type=Path)
    ap.add_argument("--id", required=True, help="혜택 id (영문 snake_case)")
    ap.add_argument("--native", action="store_true", help="PDF를 Gemini에 그대로 전달")
    args = ap.parse_args()

    if not gemini.available():
        sys.exit(".env에 GEMINI_API_KEY를 넣어주세요.")
    content = build_content(args.file, args.native)
    content.append(f"위 공고문을 Benefit 스키마로 변환해줘. id는 '{args.id}'로 해.")
    try:
        b = gemini.generate(SYSTEM, content, Benefit, temperature=0, model=MODEL)
    except Exception as e:  # noqa: BLE001
        sys.exit(f"변환 실패: {e}")
    b.id, b.data_status = args.id, "sample"

    known = set(FIELDS) | set(DERIVED)
    for c in b.conditions:
        if c.kind != "manual" and c.field not in known:
            print(f"⚠️  {c.no}번 조건의 field '{c.field}'는 지원하지 않아 manual로 바꿨어요: {c.label}")
            c.kind, c.field = "manual", None

    out = ROOT / "data" / "benefits" / f"{b.id}.json"
    out.write_text(json.dumps(b.model_dump(), ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"저장: {out}\n조건 {len(b.conditions)}개 — 원문과 대조 검수 후 data_status를 'verified'로 바꿔주세요.")


if __name__ == "__main__":
    main()
