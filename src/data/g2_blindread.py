"""Đọc mù lại các ô bằng chứng TEST của G2 (G3 điều kiện 2, issue #31).

Lượt kiểm PDF đầu tiên (`pdf_spotcheck_done.csv`) do Claude đọc trong lúc thấy số của nguồn A, nên
không phải đọc mù. Module này làm hai việc:

    form     tạo phiếu đọc mù cho các ô TEST của bảng còn giữ: phiếu KHÔNG có số, đơn vị hay kết quả
             lượt trước, chỉ có vị trí ô (mã, báo cáo, phạm vi, năm, chỉ tiêu, mã dòng, link, gợi ý trang),
             kèm prompt cho model đọc, mỗi mã một file.
    compare  đối chiếu số đọc mù với nguồn A và với lượt Claude đọc. Mặc định chỉ in số đếm và check_id;
             --detail-out ghi số liệu của các ô cần người xem (file đó chỉ đưa cho người kiểm).

    python -m src.data.g2_blindread form --out data/gold/g2/pdf_blindread_form_test.csv --batches <thư mục>
    python -m src.data.g2_blindread compare --blind data/gold/g2/pdf_blindread_test.csv

Một ô CONFIRMED khi số đọc mù khớp nguồn A và khớp lượt Claude đọc, dung sai như `apply-pdf`
(`g2_gold.compare_cell`: một đơn vị in hoặc 0,05%).
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

from src.data.g2_gold import MATCH_REL_TOL, UNIT_MULT, compare_cell, parse_number

CHECKS = Path("data/gold/g2/pdf_spotcheck_done.csv")
TABLES = Path("data/gold/g2/tables_verified.jsonl")
SPLIT = Path("data/splits/g2_ticker_split.json")

FORM_COLS = ["check_id", "ticker", "statement", "scope", "year", "item_name", "pdf_line_hint",
             "pdf_file", "pdf_url", "page"]
BLIND_COLS = ["check_id", "pdf_value_as_printed", "pdf_unit", "page_found", "pdf_label", "note"]
# Cột của phiếu lượt đầu không được lọt vào phiếu đọc mù.
LEAKY = ("value", "printed", "unit", "label", "resolution", "note", "checked", "used_by_qa")

STATEMENT_VI = {"balance_sheet": "Bảng cân đối kế toán (B01-DN)",
                "income_statement": "Báo cáo kết quả hoạt động kinh doanh (B02-DN)"}
SCOPE_VI = {"consolidated": "HỢP NHẤT", "separate": "RIÊNG (công ty mẹ)"}

PROMPT_HEAD = """Tôi gửi kèm báo cáo tài chính đã kiểm toán của công ty {ticker} (file: {files}).
Phần lớn là bản scan. Hãy đọc trong PDF số tiền của từng ô ở bảng dưới đây.

Quy tắc:
1. Chỉ đọc từ PDF đính kèm. Không tra web, không dùng trí nhớ, không tự tính hay suy ra từ dòng khác.
2. Đọc đúng loại báo cáo ghi ở cột "phạm vi" (HỢP NHẤT hoặc RIÊNG) và đúng báo cáo ở cột "báo cáo".
3. Lấy cột số của năm tài chính ghi ở cột "năm" (kỳ kết thúc 31/12 của năm đó): với bảng cân đối là
   cột "Số cuối năm", với kết quả kinh doanh là cột "Năm nay". Không lấy cột năm trước.
4. "mã dòng" là mã số dòng trên mẫu TT200; "trang" chỉ là gợi ý, có thể sai. Nếu tên dòng trong PDF khác
   tên ở cột "chỉ tiêu" thì ghi tên in trong PDF vào cột pdf_label.
5. Chép số đúng như in, giữ nguyên dấu chấm/phẩy và dấu ngoặc, ví dụ 1.234.567.890 hoặc (12.345).
6. pdf_unit là đơn vị ghi ở đầu bảng: VND, nghìn, triệu hoặc tỷ.
7. Không đọc được hoặc không chắc chắn từng chữ số thì ghi UNREADABLE vào pdf_value_as_printed và nói lý do ở note.
   Không đoán.

Trả lời bằng đúng một khối CSV, không thêm gì khác, header như sau:
{header}

Các ô cần đọc:

| check_id | file | báo cáo | phạm vi | năm | chỉ tiêu | mã dòng | trang |
|---|---|---|---|---|---|---|---|
"""


def _read_csv(path: Path) -> list[dict]:
    with open(path, encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def build_form(checks: list[dict], table_status: dict[str, str], test_tickers: set[str]) -> list[dict]:
    """Phiếu đọc mù: ô TEST của bảng KEEP, sắp theo mã rồi file. Không chép cột số nào."""
    form = []
    for r in checks:
        if r["ticker"] not in test_tickers or table_status.get(r["table_id"]) != "KEEP":
            continue
        name = r["pdf_url"].rstrip("/").rsplit("/", 1)[-1]
        form.append({"check_id": r["check_id"], "ticker": r["ticker"], "statement": r["statement"],
                     "scope": r["scope"], "year": r["year"], "item_name": r["item_name_A"],
                     "pdf_line_hint": r["pdf_line_hint"], "pdf_file": f'{r["ticker"]}/{name}',
                     "pdf_url": r["pdf_url"], "page": r["page"]})
    form.sort(key=lambda f: (f["ticker"], f["pdf_file"], f["check_id"]))
    return form


def prompts(form: list[dict]) -> dict[str, str]:
    """Prompt cho model đọc, mỗi mã một prompt."""
    by_ticker = defaultdict(list)
    for f in form:
        by_ticker[f["ticker"]].append(f)
    out = {}
    for ticker, fs in sorted(by_ticker.items()):
        files = sorted({f["pdf_file"].split("/", 1)[1] for f in fs})
        text = PROMPT_HEAD.format(ticker=ticker, files=", ".join(files), header=",".join(BLIND_COLS))
        for f in fs:
            text += (f'| {f["check_id"]} | {f["pdf_file"].split("/", 1)[1]} | {STATEMENT_VI[f["statement"]]} | '
                     f'{SCOPE_VI[f["scope"]]} | {f["year"]} | {f["item_name"]} | {f["pdf_line_hint"]} | '
                     f'{f["page"]} |\n')
        out[ticker] = text
    return out


def _to_vnd(printed: str, unit: str) -> tuple[float | None, float | None]:
    mult = UNIT_MULT.get(str(unit).strip().lower())
    if mult is None:
        return None, None
    try:
        return parse_number(printed) * mult, mult
    except ValueError:
        return None, None


def compare(checks: dict[str, dict], want: list[str], blind_rows: list[dict]) -> dict:
    """Trạng thái từng ô: CONFIRMED, MISMATCH_A, MISMATCH_CLAUDE, UNREADABLE, BAD_INPUT, MISSING."""
    blind, dup = {}, []
    for r in blind_rows:
        cid = (r.get("check_id") or "").strip()
        if cid in blind:
            dup.append(cid)
        blind[cid] = r
    status = {}
    for cid in want:
        ref, b = checks[cid], blind.get(cid)
        if b is None:
            status[cid] = "MISSING"
            continue
        printed = (b.get("pdf_value_as_printed") or "").strip()
        if printed.upper() == "UNREADABLE":
            status[cid] = "UNREADABLE"
            continue
        c = compare_cell(float(ref["value_A_vnd"]), printed, b.get("pdf_unit", ""))
        if c["match_status"] != "MATCH":
            status[cid] = "BAD_INPUT" if c["match_status"] == "BAD_INPUT" else "MISMATCH_A"
            continue
        bv, bm = _to_vnd(printed, b["pdf_unit"])
        cv, cm = _to_vnd(ref["pdf_value_as_printed"], ref["pdf_unit"])
        ok = cv is not None and abs(bv - cv) <= max(bm, cm, MATCH_REL_TOL * abs(bv))
        status[cid] = "CONFIRMED" if ok else "MISMATCH_CLAUDE"
    return {"status": status, "counts": dict(sorted(Counter(status.values()).items())),
            "duplicates": sorted(set(dup)), "unknown_ids": sorted(set(blind) - set(want))}


def _load_form_inputs(a) -> tuple[list[dict], dict[str, str], set[str]]:
    checks = _read_csv(Path(a.checks))
    status = {}
    with open(a.tables, encoding="utf-8") as fh:
        for line in fh:
            t = json.loads(line)
            status[t["table_id"]] = t["status"]
    test = set(json.loads(Path(a.split).read_text(encoding="utf-8"))["TEST"])
    return checks, status, test


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="G2: đọc mù lại các ô TEST (#31, điều kiện 2)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("form", help="tạo phiếu đọc mù và prompt")
    f.add_argument("--out", required=True, help="phiếu CSV (không ghi đè)")
    f.add_argument("--batches", help="thư mục ghi prompt <MÃ>.md (không ghi đè)")
    c = sub.add_parser("compare", help="đối chiếu kết quả đọc mù")
    c.add_argument("--form", default="data/gold/g2/pdf_blindread_form_test.csv")
    c.add_argument("--blind", required=True)
    c.add_argument("--detail-out", help="ghi số liệu các ô cần người xem (không ghi đè)")
    for p in (f, c):
        p.add_argument("--checks", default=str(CHECKS))
    f.add_argument("--tables", default=str(TABLES))
    f.add_argument("--split", default=str(SPLIT))
    a = ap.parse_args(argv)

    if a.cmd == "form":
        form = build_form(*_load_form_inputs(a))
        with open(a.out, "x", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, FORM_COLS, lineterminator="\n")
            w.writeheader()
            w.writerows(form)
        if a.batches:
            d = Path(a.batches)
            d.mkdir(parents=True, exist_ok=False)
            for ticker, text in prompts(form).items():
                (d / f"{ticker}.md").write_text(text, encoding="utf-8")
        print(f"{len(form)} ô, {len({x['ticker'] for x in form})} mã, {len({x['pdf_url'] for x in form})} file PDF")
        return 0

    checks = {r["check_id"]: r for r in _read_csv(Path(a.checks))}
    want = [r["check_id"] for r in _read_csv(Path(a.form))]
    raw = Path(a.blind).read_bytes()
    res = compare(checks, want, list(csv.DictReader(raw.decode("utf-8-sig").splitlines())))
    print(f"blind sha256: {hashlib.sha256(raw).hexdigest()}")
    print(f"tổng {len(want)} ô: " + ", ".join(f"{k} {v}" for k, v in res["counts"].items()))
    if res["duplicates"]:
        print(f"check_id lặp: {res['duplicates']}")
    if res["unknown_ids"]:
        print(f"check_id không có trong phiếu: {res['unknown_ids']}")
    need = [cid for cid in want if res["status"][cid] != "CONFIRMED"]
    for cid in need:
        print(f"  cần xem: {cid} [{res['status'][cid]}]")
    if a.detail_out and need:
        blind = {r["check_id"]: r for r in csv.DictReader(raw.decode("utf-8-sig").splitlines())}
        cols = ["check_id", "status", "value_A_vnd", "claude_printed", "claude_unit", "claude_page",
                "blind_printed", "blind_unit", "blind_page", "blind_label", "blind_note", "pdf_url"]
        with open(a.detail_out, "x", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, cols)
            w.writeheader()
            for cid in need:
                r, b = checks[cid], blind.get(cid, {})
                w.writerow({"check_id": cid, "status": res["status"][cid], "value_A_vnd": r["value_A_vnd"],
                            "claude_printed": r["pdf_value_as_printed"], "claude_unit": r["pdf_unit"],
                            "claude_page": r["page"], "blind_printed": b.get("pdf_value_as_printed", ""),
                            "blind_unit": b.get("pdf_unit", ""), "blind_page": b.get("page_found", ""),
                            "blind_label": b.get("pdf_label", ""), "blind_note": b.get("note", ""),
                            "pdf_url": r["pdf_url"]})
    ok = not need and not res["duplicates"] and not res["unknown_ids"]
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
