"""Question Specification parser, rules-first (issue #7).

Contract: docs/FORMULA_POLICY.md v1.3 section 3 and schemas/question_spec_schema.json v1.1.

Input is ``question_vi`` plus the visible table metadata only: ticker, statement, scope,
years and the item_code/item_name list. The parser never receives a candidate or gold, and
it ignores cell values.

Rules (FORMULA_POLICY 2.1, 3.1):
- the operation comes from Vietnamese keywords. "tăng/giảm" with % is growth, without %
  it is difference. "chiếm", "tỷ trọng", "biên lợi nhuận" mean share_margin. "là/bằng/đạt
  bao nhiêu" for one period is lookup;
- for growth/difference, "X năm B so với năm A" or "từ năm A đến năm B" gives base A and
  compare B. Two years with no stated direction give UNKNOWN; the parser does not guess;
- items are matched against the visible table names, plus a small alias list that maps
  question wording to provider labels (for example "doanh thu thuần" -> "Doanh số thuần").
  The alias list grows on DEV only, never after looking at TEST;
- out-of-scope phrasing (ROE/ROA, averages, CAGR, quarters, change of a ratio, two
  companies, separate vs consolidated) gives status OUT_OF_SCOPE.

Whenever an essential field is uncertain the status is UNKNOWN. The reasons are returned by
``build_spec`` (the schema itself has no free-text field).

Run on a qa_inputs file:
    python -m src.verifiers.question_spec --inputs data/inputs/qa_inputs.jsonl --out specs.jsonl
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

__all__ = ["PARSER_VERSION", "GoldLeakError", "InputError", "build_spec", "parse_question"]

PARSER_VERSION = "1.0"  # frozen 22/12/2026 (#27, tag method-v1.0)

_CONTEXT_KEYS = frozenset({"table_id", "ticker", "statement", "scope", "period_type", "years", "rows"})
_ROW_KEYS = frozenset({"item_code", "item_name", "year", "value", "unit"})
_TABLE_SCOPES = {"separate", "consolidated"}


class InputError(ValueError):
    """Parser input is malformed or not allowed."""


class GoldLeakError(InputError):
    """Parser input carries a gold/label field."""


# --------------------------------------------------------------------------- normalisation


def _norm(text: str) -> str:
    """Lowercase, drop Vietnamese diacritics, keep letters/digits/% only, pad with spaces so that
    phrase matching can use ' phrase ' as a word boundary."""
    s = text.lower().replace("đ", "d")
    s = unicodedata.normalize("NFD", s)
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    s = re.sub(r"[^a-z0-9%]+", " ", s)
    return " " + " ".join(s.split()) + " "


def _has(text_n: str, *phrases: str) -> bool:
    return any(f" {_norm(p).strip()} " in text_n for p in phrases)


# --------------------------------------------------------------------------- vocabulary

# Question wording -> provider labels in source A (FORMULA_POLICY 2.2; mapping to the VAS line on
# the PDF is confirmed by audit D4). Display name first. Extend on DEV only.
ALIASES: dict[str, tuple[str, ...]] = {
    "Doanh thu thuần": ("doanh số thuần", "doanh thu thuần", "doanh thu thuần về bán hàng và cung cấp dịch vụ"),
    "Lợi nhuận gộp": ("lãi gộp", "lợi nhuận gộp", "lợi nhuận gộp về bán hàng và cung cấp dịch vụ"),
    "Lợi nhuận sau thuế": ("lãi/(lỗ) thuần sau thuế", "lợi nhuận sau thuế thu nhập doanh nghiệp", "lợi nhuận sau thuế"),
    "Lợi nhuận sau thuế của cổ đông công ty mẹ": ("lợi nhuận của cổ đông của công ty mẹ",),
    "Lợi nhuận trước thuế": ("lãi/(lỗ) ròng trước thuế", "tổng lợi nhuận kế toán trước thuế", "lợi nhuận trước thuế"),
    "Giá vốn hàng bán": ("giá vốn hàng bán",),
    "Tổng tài sản": ("tổng tài sản", "tổng cộng tài sản"),
    "Nợ phải trả": ("nợ phải trả",),
    "Vốn chủ sở hữu": ("vốn chủ sở hữu",),
    "Tổng nguồn vốn": ("tổng cộng nguồn vốn", "tổng nguồn vốn"),
}
# Extra question phrasings for the same display names.
_PHRASES: dict[str, tuple[str, ...]] = {
    "Doanh thu thuần": ("doanh thu thuần", "doanh số thuần"),
    "Lợi nhuận gộp": ("lợi nhuận gộp", "lãi gộp"),
    "Lợi nhuận sau thuế": ("lợi nhuận sau thuế", "lãi sau thuế", "lnst"),
    "Lợi nhuận sau thuế của cổ đông công ty mẹ": (
        "lợi nhuận sau thuế của cổ đông công ty mẹ",
        "lợi nhuận sau thuế của công ty mẹ",
        "lnst của cổ đông công ty mẹ",
        "lợi nhuận của cổ đông công ty mẹ",
    ),
    "Lợi nhuận trước thuế": ("lợi nhuận trước thuế", "lãi trước thuế"),
    "Giá vốn hàng bán": ("giá vốn hàng bán", "giá vốn"),
    "Tổng tài sản": ("tổng tài sản",),
    "Nợ phải trả": ("nợ phải trả", "tổng nợ phải trả"),
    "Vốn chủ sở hữu": ("vốn chủ sở hữu",),
    "Tổng nguồn vốn": ("tổng nguồn vốn", "tổng cộng nguồn vốn"),
}

# share_margin registry (FORMULA_POLICY 2.2): named margins and the allowed (part, whole) pairs.
_MARGINS = {
    "gross": (("biên lợi nhuận gộp", "biên lãi gộp", "tỷ suất lợi nhuận gộp"), "Lợi nhuận gộp", "Doanh thu thuần"),
    "net": (
        ("biên lợi nhuận ròng", "biên lợi nhuận sau thuế", "biên lnst", "biên lãi ròng", "tỷ suất lợi nhuận sau thuế"),
        "Lợi nhuận sau thuế",
        "Doanh thu thuần",
    ),
}
_ASSET_WHOLE = "Tổng tài sản"
# "tỷ trọng X trong tổng tài sản": X must be an asset line (FORMULA_POLICY 2.2), not any bs_ code.
# Net asset lines of source A only: no liabilities/equity, no totals, no contra accounts (dự phòng,
# khấu hao lũy kế) and no gross cost (nguyên giá). Extend on DEV only.
_ASSET_PARTS = frozenset({
    "bs_tai_san_ngan_han", "bs_tien_va_tuong_duong_tien", "bs_tien", "bs_cac_khoan_tuong_duong_tien",
    "bs_dau_tu_ngan_han", "bs_gia_tri_thuan_dau_tu_ngan_han", "bs_cac_khoan_phai_thu",
    "bs_phai_thu_khach_hang", "bs_hang_ton_kho", "bs_hang_ton_kho_rong_746c904f",
    "bs_tai_san_luu_dong_khac", "bs_tai_san_dai_han", "bs_phai_thu_dai_han", "bs_tai_san_co_dinh",
    "bs_gtcl_tscd_huu_hinh", "bs_gtcl_tai_san_co_dinh_vo_hinh", "bs_bat_dong_san_dau_tu",
    "bs_tai_san_do_dang_dai_han", "bs_xay_dung_co_ban_do_dang", "bs_dau_tu_dai_han",
    "bs_tai_san_dai_han_khac", "bs_loi_the_thuong_mai",
})

_OUT_OF_SCOPE = (
    "roe", "roa", "p/e", "eps tự tính", "bình quân", "trung bình", "cagr", "tăng trưởng kép",
    "ttm", "lũy kế", "bán niên", "6 tháng", "9 tháng", "điểm phần trăm",
    "biên lợi nhuận trước thuế", "biên lợi nhuận hoạt động", "biên ebit", "ebitda",
    # Pilot (D2 source decision): EPS and EBIT/EBITDA stay out until D4 confirms these lines.
    "eps", "ebit", "trên cổ phiếu", "trên mỗi cổ phiếu",
)
_GROWTH_WORDS = ("tăng", "giảm", "tăng trưởng")
# Checked before the share words, so "tỷ lệ tăng doanh thu" is growth, not share_margin.
_GROWTH_PHRASES = ("tốc độ tăng trưởng", "tỷ lệ tăng trưởng", "mức tăng trưởng", "tỷ lệ tăng", "tỷ lệ giảm")
# Ratio words that make a growth/difference a change of a ratio (out of scope).
_RATIO_WORDS = ("chiếm", "tỷ trọng", "biên lợi nhuận", "tỷ suất")
_DIFF_WORDS = ("tăng", "giảm", "chênh lệch", "nhiều hơn", "ít hơn", "cao hơn", "thấp hơn")
# "biên lãi" too: the margin aliases of _MARGINS ("biên lãi gộp", "biên lãi ròng") must reach share_margin.
_SHARE_WORDS = ("chiếm", "tỷ trọng", "tỷ lệ", "biên lợi nhuận", "biên lãi", "tỷ suất")
_LOOKUP_WORDS = ("là bao nhiêu", "bằng bao nhiêu", "đạt bao nhiêu", "là bao nhiêu tiền")
_NON_TICKERS = {"VND", "EPS", "ROE", "ROA", "TTM", "USD", "HNX", "HSX", "BCTC", "LNST"}
# Scale words are matched WITH diacritics: without them "tỷ" collides with "công ty" and "đồng"
# with "cổ đông". Unaccented questions are covered by the two-word forms ("ty dong", …).
_SCALES = (
    (r"tỷ|tỉ", "ty dong", "billion"),
    (r"triệu", "trieu dong", "million"),
    (r"nghìn|ngàn", "nghin dong", "thousand"),
    (r"đồng", None, "unit"),
)


# --------------------------------------------------------------------------- item matching


@dataclass(frozen=True)
class _Item:
    name: str  # display name (table name when resolved, else alias display name)
    code: str | None
    key: str  # identity used to decide "same item"


def _table_items(context: Mapping[str, Any]) -> dict[str, tuple[str, str]]:
    """normalised item_name -> (item_code, item_name), first occurrence wins."""
    items: dict[str, tuple[str, str]] = {}
    for row in context.get("rows", []):
        items.setdefault(_norm(row["item_name"]), (row["item_code"], row["item_name"]))
    return items


def _resolve_alias(display: str, table: dict[str, tuple[str, str]]) -> _Item:
    for label in ALIASES.get(display, ()):
        hit = table.get(_norm(label))
        if hit:
            return _Item(name=hit[1], code=hit[0], key=hit[0])
    return _Item(name=display, code=None, key="alias:" + display)


def _find_items(segment_n: str, table: dict[str, tuple[str, str]]) -> list[_Item]:
    """Longest non-overlapping item mentions in a normalised text segment, in reading order."""
    found: list[tuple[int, int, _Item]] = []
    for display, phrases in _PHRASES.items():
        for p in phrases:
            pn = _norm(p).strip()
            for m in re.finditer(rf"(?<= ){re.escape(pn)}(?= )", segment_n):
                found.append((m.start(), m.end(), _resolve_alias(display, table)))
    for name_n, (code, name) in table.items():
        pn = name_n.strip()
        if not pn:
            continue
        for m in re.finditer(rf"(?<= ){re.escape(pn)}(?= )", segment_n):
            found.append((m.start(), m.end(), _Item(name=name, code=code, key=code)))
    found.sort(key=lambda t: (-(t[1] - t[0]), t[0]))
    taken: list[tuple[int, int, _Item]] = []
    for s, e, it in found:
        if all(e <= ts or s >= te for ts, te, _ in taken):
            taken.append((s, e, it))
    taken.sort(key=lambda t: t[0])
    return [it for _, _, it in taken]


def _single_item(segment_n: str, table: dict[str, tuple[str, str]], reasons: list[str], label: str) -> _Item | None:
    items = _find_items(segment_n, table)
    keys = {it.key for it in items}
    if not items:
        reasons.append(f"{label}: no known item in question")
        return None
    if len(keys) > 1:
        reasons.append(f"{label}: several items mentioned ({', '.join(sorted({it.name for it in items}))})")
        return None
    return items[0]


# --------------------------------------------------------------------------- periods


_YEAR = re.compile(r"(?<= )(19[9]\d|20\d\d|2100)(?= )")


def _years(text_n: str) -> list[int]:
    out: list[int] = []
    for m in _YEAR.finditer(text_n):
        y = int(m.group(1))
        if y not in out:
            out.append(y)
    return out


def _base_compare(text_n: str, years: list[int], reasons: list[str]) -> tuple[int | None, int | None]:
    """FORMULA_POLICY 2.1: 'B so với A' and 'từ A đến B' give base A, compare B. Otherwise UNKNOWN."""
    m = re.search(r" tu (?:nam )?(\d{4}) (?:\S+ ){0,3}?den (?:nam )?(\d{4}) ", text_n)
    if m:
        return int(m.group(1)), int(m.group(2))
    m = re.search(r" so voi (?:nam )?(\d{4}) ", text_n)  # the year right after "so với" is the base
    if m and len(years) == 2 and int(m.group(1)) in years:
        base = int(m.group(1))
        return base, next(y for y in years if y != base)
    if len(years) == 1 and _has(text_n, "so với năm trước", "so với năm liền trước", "so với năm ngoái"):
        return years[0] - 1, years[0]
    reasons.append("period: base/compare years not stated unambiguously")
    return None, None


# --------------------------------------------------------------------------- spec assembly


def _operand(role: str, item: _Item | None, year: int | None) -> dict:
    return {
        "role": role,
        "item": {"item_name_vi": item.name if item else "UNKNOWN", "item_code": item.code if item else None},
        "period": {"year": year if year is not None else "UNKNOWN"},
    }


def _detect_operation(q: str, percent: bool) -> str:
    if _has(q, *_GROWTH_PHRASES):
        return "growth"
    if _has(q, *_SHARE_WORDS):
        return "share_margin"
    if percent and _has(q, *_GROWTH_WORDS):
        return "growth"
    if _has(q, *_DIFF_WORDS):
        return "difference"
    if _has(q, *_LOOKUP_WORDS):
        return "lookup"
    return "UNKNOWN"


def _tickers(question_vi: str) -> set[str]:
    return {t for t in re.findall(r"(?<![A-Za-z])[A-Z]{3}(?![A-Za-z])", question_vi) if t not in _NON_TICKERS}


def _check_input(question_vi: Any, context: Any) -> None:
    if not isinstance(question_vi, str) or not question_vi.strip():
        raise InputError("question_vi must be a non-empty string")
    if not isinstance(context, Mapping):
        raise InputError("visible_context must be an object")
    stack: list[Any] = [context]
    while stack:
        cur = stack.pop()
        if isinstance(cur, Mapping):
            for k, v in cur.items():
                if isinstance(k, str) and k.lower().startswith("gold"):
                    raise GoldLeakError(f"visible_context carries a gold field {k!r}")
                stack.append(v)
        elif isinstance(cur, list):
            stack.extend(cur)
    extra = set(context) - _CONTEXT_KEYS
    if extra:
        raise InputError(f"visible_context has unexpected keys {sorted(extra)}")
    for row in context.get("rows", []):
        if not isinstance(row, Mapping) or set(row) - _ROW_KEYS or not isinstance(row.get("item_name"), str):
            raise InputError(f"unexpected row shape: {row!r}")


def build_spec(question_id: str, question_vi: str, visible_context: Mapping[str, Any]) -> tuple[dict, list[str]]:
    """Return (spec, reasons). ``spec`` follows question_spec_schema.json v1.1. ``reasons``
    explains every UNKNOWN / OUT_OF_SCOPE decision; entries starting with "note:" are
    metadata observations for downstream checks and do not change the status."""
    _check_input(question_vi, visible_context)
    q = _norm(question_vi)
    table = _table_items(visible_context)
    reasons: list[str] = []
    unknown: list[str] = []

    table_scope = visible_context.get("scope")
    asks_consolidated = _has(q, "hợp nhất")
    asks_separate = _has(q, "báo cáo riêng", "bctc riêng", "riêng lẻ", "công ty mẹ riêng")
    scope = "consolidated" if asks_consolidated else "separate" if asks_separate else (
        table_scope if table_scope in _TABLE_SCOPES else "UNKNOWN"
    )

    spec: dict[str, Any] = {
        "question_id": question_id,
        "status": "OK",
        "operation": "UNKNOWN",
        "operand_requirements": [],
        "scope": scope,
        "output_unit": "UNKNOWN",
        "requested_scale": None,
        "direction": "none",
        "unknown_fields": unknown,
        "parser": {"method": "rules", "version": PARSER_VERSION},
    }

    def out_of_scope(why: str) -> tuple[dict, list[str]]:
        reasons.append(f"out of scope: {why}")
        spec["status"] = "OUT_OF_SCOPE"
        return spec, reasons

    # --- out of scope first (FORMULA_POLICY 2.3)
    hit = next((p for p in _OUT_OF_SCOPE if _has(q, p)), None)
    if hit is None and re.search(r"\bquý\b", unicodedata.normalize("NFC", question_vi.lower())):
        hit = "quý"  # quarterly data; checked with diacritics so "quỹ" (fund) is not caught
    if hit:
        return out_of_scope(f"'{hit}'")
    if asks_consolidated and asks_separate:
        return out_of_scope("compares separate and consolidated statements")
    tickers = _tickers(question_vi)
    if len(tickers) > 1:
        return out_of_scope(f"mentions several companies {sorted(tickers)}")
    table_ticker = visible_context.get("ticker")
    if tickers and table_ticker and tickers != {table_ticker}:
        reasons.append(f"company: question names {min(tickers)}, table is {table_ticker}")
        unknown.append("company")

    # --- operation
    percent = "%" in question_vi or _has(q, "phần trăm")
    operation = _detect_operation(q, percent)
    spec["operation"] = operation
    if operation == "UNKNOWN":
        reasons.append("operation: no known keyword")
        unknown.append("operation")
        spec["status"] = "UNKNOWN"
        return spec, reasons
    if operation == "share_margin" and _has(q, "tăng", "giảm", "thay đổi", "so với"):
        return out_of_scope("change of a ratio between periods")
    if operation in ("growth", "difference") and _has(q, *_RATIO_WORDS):
        return out_of_scope("change of a ratio between periods")

    years = _years(q)

    if operation == "share_margin":
        spec["output_unit"] = "percent"
        part, whole = _share_operands(q, table, reasons)
        if part == "OUT_OF_SCOPE":
            return out_of_scope("(part, whole) pair is not in the Formula Registry")
        if part is None or whole is None:
            unknown.append("item")
        year = years[0] if len(years) == 1 else None
        if year is None:
            reasons.append(f"period: share needs exactly one year, found {years or 'none'}")
            unknown.append("period")
        spec["operand_requirements"] = [_operand("part", part, year), _operand("whole", whole, year)]

    elif operation == "lookup":
        item = _single_item(q, table, reasons, "item")
        if _per_share(item):
            return out_of_scope(f"per-share item '{item.name}' (EPS, pilot excludes it until D4)")
        if item is None:
            unknown.append("item")
        year = years[0] if len(years) == 1 else None
        if year is None:
            reasons.append(f"period: lookup needs exactly one year, found {years or 'none'}")
            unknown.append("period")
        if percent:
            reasons.append("output_unit: lookup of a money item asked in percent")
            unknown.append("output_unit")
        spec["operand_requirements"] = [_operand("value", item, year)]
        _money_unit(spec, q, question_vi, item)

    else:  # growth / difference
        item = _single_item(q, table, reasons, "item")
        if _per_share(item):
            return out_of_scope(f"per-share item '{item.name}' (EPS, pilot excludes it until D4)")
        if item is None:
            unknown.append("item")
        base, compare = _base_compare(q, years, reasons) if years else (None, None)
        if not years:
            reasons.append("period: no year in question")
        if base is None or compare is None or base == compare:
            unknown.append("period")
            base = compare = None
        spec["operand_requirements"] = [_operand("base", item, base), _operand("compare", item, compare)]
        decrease = _has(q, "giảm")
        increase = _has(q, "tăng") and not _has(q, "tăng trưởng")  # "tăng trưởng" alone states no sign
        spec["direction"] = "increase" if increase and not decrease else "decrease" if decrease and not increase else "none"
        if operation == "growth":
            spec["output_unit"] = "percent"
        else:
            _money_unit(spec, q, question_vi, item)

    _metadata_notes(spec, visible_context, reasons)
    if unknown:
        spec["status"] = "UNKNOWN"
    return spec, reasons


def _metadata_notes(spec: dict, context: Mapping[str, Any], reasons: list[str]) -> None:
    """Trace-only notes. They never change status: a cell missing from the visible table is
    MISSING_EVIDENCE for the Evidence check, and a table scope of UNKNOWN is SCOPE_UNVERIFIED
    (FORMULA_POLICY 5, 6). Turning them into SPEC_UNKNOWN would mislabel the U stress cases."""
    years = set(context.get("years") or []) | {r.get("year") for r in context.get("rows", [])}
    for o in spec["operand_requirements"]:
        if o["item"]["item_code"] is None and o["item"]["item_name_vi"] != "UNKNOWN":
            reasons.append(f"note: {o['role']} item '{o['item']['item_name_vi']}' not in visible table (Evidence check)")
        y = o["period"]["year"]
        if isinstance(y, int) and y not in years:
            reasons.append(f"note: {o['role']} year {y} not in visible table (Evidence check)")
    if context.get("period_type", "annual") != "annual":
        reasons.append(f"note: table period_type is {context.get('period_type')!r}, spec is annual (Period check)")
    if spec["scope"] == "UNKNOWN":
        reasons.append("note: scope UNKNOWN in table metadata (SCOPE_UNVERIFIED, policy 5)")


def _per_share(item: _Item | None) -> bool:
    return item is not None and ("eps" in (item.code or "").lower() or " tren co phieu " in _norm(item.name))


def _money_unit(spec: dict, q: str, question_vi: str, item: _Item | None) -> None:
    spec["output_unit"] = "VND_per_share" if _per_share(item) else "VND"
    raw = unicodedata.normalize("NFC", question_vi.lower())
    for accented, plain, scale in _SCALES:
        if re.search(rf"(?<!\w)(?:{accented})(?!\w)", raw) or (plain and _has(q, plain)):
            spec["requested_scale"] = scale
            return


def _share_operands(q: str, table: dict[str, tuple[str, str]], reasons: list[str]):
    """(part, whole) for share_margin. Returns ("OUT_OF_SCOPE", None) for pairs outside the registry."""
    for phrases, part_name, whole_name in _MARGINS.values():
        if _has(q, *phrases):
            return _resolve_alias(part_name, table), _resolve_alias(whole_name, table)
    if _has(q, "biên lợi nhuận", "tỷ suất"):
        reasons.append("item: margin type not named (gộp / sau thuế)")
        return None, None

    for sep in (" chiem ", " ty trong ", " ty le "):
        if sep in q:
            left, right = q.split(sep, 1)
            left, right = left + " ", " " + right  # keep the space padding used for word matching
            break
    else:
        reasons.append("item: cannot locate part and whole")
        return None, None
    if sep != " chiem ":  # "tỷ trọng X trong Y" / "tỷ lệ X trên Y"
        m = re.search(r" (?:trong|tren|so voi) ", right)
        if not m:
            reasons.append("item: cannot split part and whole")
            return None, None
        left, right = right[: m.start() + 1], right[m.start() :]
    part = _single_item(left, table, reasons, "part")
    whole = _single_item(right, table, reasons, "whole")
    if part is None or whole is None:
        return part, whole
    if _pair_allowed(part, whole, table):
        return part, whole
    return "OUT_OF_SCOPE", None


def _pair_allowed(part: _Item, whole: _Item, table: dict[str, tuple[str, str]]) -> bool:
    names = {(part.key, whole.key)}
    total_assets = _resolve_alias(_ASSET_WHOLE, table)
    if whole.key == total_assets.key:
        return part.code in _ASSET_PARTS
    equity, liabilities, total_cap = (_resolve_alias(n, table) for n in ("Vốn chủ sở hữu", "Nợ phải trả", "Tổng nguồn vốn"))
    # Registry pairs are (part, whole) whatever the wording: "lãi gộp chiếm bao nhiêu % doanh
    # thu thuần" is the gross margin of policy 2.2, the same pair as "biên lợi nhuận gộp".
    margins = {(_resolve_alias(p, table).key, _resolve_alias(w, table).key) for _, p, w in _MARGINS.values()}
    return names <= {(equity.key, total_cap.key), (liabilities.key, total_cap.key)} | margins


def parse_question(question_id: str, question_vi: str, visible_context: Mapping[str, Any]) -> dict:
    """Question Spec only (see ``build_spec`` for the reasons)."""
    return build_spec(question_id, question_vi, visible_context)[0]


# --------------------------------------------------------------------------- CLI


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Parse Vietnamese questions into Question Specs (rules-first).")
    ap.add_argument("--inputs", type=Path, required=True, help="qa_inputs.jsonl (question_id, question_vi, visible_context)")
    ap.add_argument("--out", type=Path, required=True, help="output specs .jsonl")
    ap.add_argument("--trace", type=Path, help="optional .jsonl with the reasons per question")
    args = ap.parse_args(argv)

    counts: dict[str, int] = {}
    trace = args.trace.open("w", encoding="utf-8") if args.trace else None
    try:
        with args.inputs.open(encoding="utf-8") as f, args.out.open("w", encoding="utf-8") as out:
            for line in f:
                if not line.strip():
                    continue
                row = json.loads(line)
                extra = set(row) - {"question_id", "question_vi", "visible_context"}
                if extra:
                    raise InputError(f"input row has unexpected keys {sorted(extra)}")
                spec, reasons = build_spec(row["question_id"], row["question_vi"], row["visible_context"])
                counts[spec["status"]] = counts.get(spec["status"], 0) + 1
                out.write(json.dumps(spec, ensure_ascii=False) + "\n")
                if trace:
                    trace.write(json.dumps({"question_id": row["question_id"], "reasons": reasons}, ensure_ascii=False) + "\n")
    finally:
        if trace:
            trace.close()
    total = sum(counts.values())
    rate = counts.get("UNKNOWN", 0) / total if total else 0.0
    print(json.dumps({"written": str(args.out), "status": counts, "spec_unknown_rate": round(rate, 4)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
