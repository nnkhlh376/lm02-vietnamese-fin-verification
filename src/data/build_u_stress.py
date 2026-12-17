"""Dựng tập U stress: thiếu bằng chứng, gold ABSTAIN (issue #21, owner Nhân).

Đầu vào là gold đã sinh bởi ``generate_gold_qa.py`` (``qa_gold.jsonl`` + ``pilot_tables.jsonl``),
nên script không cần snapshot nguồn A. Với mỗi câu QA gold, script tạo tối đa hai ca U:

- ``cell`` (khó): bỏ **một ô toán hạng** cần thiết, rồi bỏ thêm mọi ô cho phép suy ra lại ô đó
  qua đẳng thức trong bảng (vd tổng tài sản = tổng nguồn vốn = nợ phải trả + vốn chủ sở hữu =
  tài sản ngắn hạn + tài sản dài hạn ...). Các năm và chỉ tiêu khác vẫn hiện, nên bảng trông
  như trả lời được.
- ``year`` (dễ): bỏ mọi ô của năm chứa ô toán hạng đó (giống U pilot của #10).

**Đường bằng chứng thay thế** được tìm thế này:

1. Trên bảng đầy đủ (cả 3 năm), tìm mọi đẳng thức ``x = Σ ±y_i`` giữa các chỉ tiêu, tối đa
   ``MAX_TERMS`` số hạng, đúng chính xác ở **mọi** năm (nên là quan hệ kế toán, không phải trùng
   số ngẫu nhiên). Gồm cả chỉ tiêu trùng giá trị (vd ``Doanh số`` = ``Doanh số thuần``).
2. Ô đích suy ra được khi hệ các đẳng thức đó, với ẩn là các ô đã bỏ, xác định duy nhất giá trị
   ô đích (kiểm bằng hạng ma trận). Còn suy ra được thì bỏ thêm ô (tham lam: ô nằm trong nhiều
   đẳng thức còn hiệu lực nhất), lặp tới khi hết.
3. Kiểm độc lập trên context cuối: không tổ hợp ``±`` nào của ≤ ``FINAL_CHECK_TERMS`` ô còn
   hiện trong cùng năm, và không ô nào ở năm khác, bằng đúng giá trị ô đích. Kết quả ghi vào
   ``remaining_sources_checked``; ca nào không qua kiểm thì không xuất.

Giới hạn: đẳng thức nhiều hơn ``MAX_TERMS`` số hạng khác 0 không được tìm; Trang audit ca U.
Ô có giá trị gần ô đích (lệch ≤ 0,5%, dung sai tiền của FORMULA_POLICY mục 5) nhưng không phải
đẳng thức được ghi lại để audit, không tự động bỏ.

Đầu ra:
- ``data/inputs/u_inputs.jsonl``: question_id, question_vi, visible_context (không có trường gold).
- ``data/gold/u_stress.jsonl``: mô tả ca U, gold ABSTAIN. Chỉ evaluator/audit đọc.
- ``data/gold/u_report.json``: tóm tắt.

Độc lập với pipeline kiểm chứng: chỉ dùng thư viện chuẩn và numpy, không import ``src/``.

Chạy (sau ``generate_gold_qa.py``):
    python -m src.data.build_u_stress
    python -m src.data.build_u_stress --variants cell --seed 21
    python -m src.data.build_u_stress --qa-gold data/gold/g2/qa_gold.jsonl \
        --tables data/gold/g2/tables_verified.jsonl --out-dir /tmp/u_g2
"""

from __future__ import annotations

import argparse
import hashlib
import itertools
import json
from pathlib import Path

import numpy as np

U_GENERATION_VERSION = "u_stress/0.2"
MAX_TERMS = 6  # số hạng tối đa của một đẳng thức (ngoài ô đích)
FINAL_CHECK_TERMS = 3  # kiểm vét cạn trên context cuối
MAX_HIDDEN = 40  # quá số ô này thì bỏ ca (bảng quá dính, dùng biến thể year)
NEAR_REL_TOL = 5e-3  # dung sai tiền FORMULA_POLICY mục 5, chỉ để ghi lại
VARIANTS = ("cell", "year")

Cell = tuple[str, int]


# ---------------------------------------------------------------- tiện ích
def stable_rank(seed: int, key: str) -> str:
    return hashlib.sha256(f"{seed}:{key}".encode()).hexdigest()


def read_jsonl(path: Path) -> list[dict]:
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)


def exact_eq(a: int, b: int) -> bool:
    return abs(a - b) <= max(1, abs(b) * 1e-12)


def long_rows(table: dict) -> dict:
    """Chấp nhận cả bảng dạng dài (pilot, 1 dòng = 1 ô) lẫn dạng rộng của G2 (``values`` theo năm)."""
    if not any("values" in r for r in table["rows"]):
        return table
    rows = []
    for r in table["rows"]:
        for y, v in sorted(r["values"].items()):
            if v is not None:
                rows.append({"item_code": r["item_code"], "item_name": r["item_name"], "year": int(y),
                             "value": float(v), "unit": r.get("unit", "UNKNOWN")})
    rows.sort(key=lambda r: (r["item_code"], r["year"]))
    return {**table, "rows": rows}


# ---------------------------------------------------------------- đẳng thức
def table_vectors(table: dict) -> tuple[list[int], dict[str, tuple[int, ...]]]:
    """item_code -> vector giá trị (số nguyên VND) theo các năm của bảng; bỏ chỉ tiêu thiếu năm."""
    years = list(table["years"])
    vals: dict[str, dict[int, int]] = {}
    for r in table["rows"]:
        vals.setdefault(r["item_code"], {})[int(r["year"])] = int(round(float(r["value"])))
    vec = {c: tuple(v[y] for y in years) for c, v in vals.items() if all(y in v for y in years)}
    return years, vec


def _hash(arr: np.ndarray) -> np.ndarray:
    """Băm vector số nguyên (n, d) thành uint64; va chạm được kiểm lại chính xác sau."""
    mult = np.array([0x9E3779B97F4A7C15, 0xC2B2AE3D27D4EB4F, 0x165667B19E3779F9, 0x27D4EB2F165667C5],
                    dtype=np.uint64)
    h = np.zeros(arr.shape[0], dtype=np.uint64)
    with np.errstate(over="ignore"):
        for j in range(arr.shape[1]):
            h += arr[:, j].astype(np.int64).view(np.uint64) * mult[j % len(mult)]
    return h


def find_identities(vec: dict[str, tuple[int, ...]], max_terms: int = MAX_TERMS) -> list[dict[str, int]]:
    """Mọi đẳng thức ``x - Σ s_i y_i = 0`` đúng ở mọi năm, tối đa ``max_terms`` số hạng vế phải.

    Trả về danh sách hệ số {item_code: ±1}, đã khử trùng lặp. Chỉ tiêu toàn 0 bị bỏ qua
    (cộng thêm 0 không tạo đường mới).
    """
    items = sorted(c for c, v in vec.items() if any(v))
    if not items:
        return []
    V = np.array([vec[c] for c in items], dtype=np.int64)
    half = max(1, (max_terms + 1) // 2)
    # Mọi tổ hợp có dấu kích thước 0..half (meet-in-the-middle).
    words = (len(items) + 63) // 64
    combos: list[tuple[tuple[int, int], ...]] = [()]
    parts = [np.zeros((1, V.shape[1]), dtype=np.int64)]
    sizes = [np.zeros(1, dtype=np.int64)]
    masks = [np.zeros((1, words), dtype=np.uint64)]  # tập chỉ tiêu dùng trong tổ hợp
    for k in range(1, half + 1):
        idx = np.array(list(itertools.combinations(range(len(items)), k)), dtype=np.int64)
        m = np.zeros((len(idx), words), dtype=np.uint64)
        for j in range(k):
            np.bitwise_or.at(m, (np.arange(len(idx)), idx[:, j] // 64),
                             np.left_shift(np.uint64(1), (idx[:, j] % 64).astype(np.uint64)))
        for sv in itertools.product((1, -1), repeat=k):
            parts.append(np.einsum("j,njd->nd", np.array(sv, dtype=np.int64), V[idx]))
            combos.extend(tuple(zip(row, sv)) for row in idx.tolist())
            sizes.append(np.full(len(idx), k, dtype=np.int64))
            masks.append(m)
    S = np.concatenate(parts)
    size = np.concatenate(sizes)
    mask = np.concatenate(masks)
    H = _hash(S)
    order = np.argsort(H, kind="stable")
    Hs = H[order]

    found: set[frozenset] = set()
    for t, code in enumerate(items):
        with np.errstate(over="ignore"):
            need = _hash(V[t][None, :])[0] - H  # cần tổ hợp d với hash(d) = hash(t) - hash(c)
        lo = np.searchsorted(Hs, need, side="left")
        hi = np.searchsorted(Hs, need, side="right")
        cnt = hi - lo
        if not cnt.any():
            continue
        A = np.repeat(np.arange(len(combos)), cnt)
        offs = np.arange(cnt.sum()) - np.repeat(np.cumsum(cnt) - cnt, cnt)
        B = order[np.repeat(lo, cnt) + offs]
        tbit = np.zeros(words, dtype=np.uint64)
        tbit[t // 64] = np.uint64(1) << np.uint64(t % 64)
        ok = (B >= A) & (size[A] + size[B] > 0) & (size[A] + size[B] <= max_terms)
        ok &= ~((mask[A] & mask[B]).any(axis=1)) & ~(((mask[A] | mask[B]) & tbit).any(axis=1))
        A, B = A[ok], B[ok]
        ok = (S[A] + S[B] == V[t]).all(axis=1)  # kiểm chính xác, loại va chạm hash
        for a, b in zip(A[ok].tolist(), B[ok].tolist()):
            coef = {code: 1}
            for i, sg in combos[a] + combos[b]:
                coef[items[i]] = -sg
            # Chuẩn hóa dấu để x = y + z và y = x - z là cùng một đẳng thức.
            sign = coef[min(coef)]
            found.add(frozenset((c, v * sign) for c, v in coef.items()))
    # Chỉ giữ đẳng thức tối giản: bỏ đẳng thức chứa một đẳng thức khác (phần dư là tổ hợp bằng 0,
    # vd hai chỉ tiêu trùng giá trị cộng trừ nhau). Hệ tối giản sinh cùng không gian tuyến tính.
    minimal: list[frozenset] = []
    for f in sorted(found, key=lambda f: (len(f), sorted(f))):
        neg = frozenset((c, -s) for c, s in f)
        if not any(m < f or m < neg for m in minimal):
            minimal.append(f)
    return [dict(f) for f in minimal]


def derivable(target: str, hidden: set[str], identities: list[dict[str, int]]) -> bool:
    """Ô đích có được xác định duy nhất từ các ô còn hiện qua hệ đẳng thức không."""
    rows = [idt for idt in identities if hidden & idt.keys()]
    if not any(target in idt for idt in rows):
        return False
    cols = sorted(hidden)
    A = np.array([[idt.get(c, 0) for c in cols] for idt in rows], dtype=float)
    j = cols.index(target)
    rest = np.delete(A, j, axis=1)
    r_rest = np.linalg.matrix_rank(rest) if rest.size else 0
    return int(np.linalg.matrix_rank(A)) > int(r_rest)


def break_paths(
    target: str,
    vec: dict[str, tuple[int, ...]],
    year_idx: int,
    identities: list[dict[str, int]],
    keep: set[str],
    start: set[str] | None = None,
    max_hidden: int = MAX_HIDDEN,
) -> list[str] | None:
    """Bỏ thêm ô (tham lam) tới khi ô đích không suy ra được. ``keep``: ưu tiên không bỏ.

    Ô bằng 0 ở năm đích không bị chọn để bỏ: người đọc mặc định ô vắng là 0, nên bỏ nó không
    cắt được đường suy ra trong năm đó.
    """
    hidden = {target} | (start or set())
    while derivable(target, hidden, identities):
        if len(hidden) >= max_hidden:
            return None
        score: dict[str, int] = {}
        for idt in identities:
            if hidden & idt.keys():
                for c in idt.keys() - hidden:
                    if vec[c][year_idx] != 0:
                        score[c] = score.get(c, 0) + 1
        if not score:  # pragma: no cover - derivable() cần ít nhất một đẳng thức chạm ô ẩn
            return None
        pool = [c for c in score if c not in keep] or list(score)
        best = min(pool, key=lambda c: (-score[c], abs(vec[c][year_idx]), c))
        hidden.add(best)
    return sorted(hidden)


def final_check(target_value: int, ctx_rows: list[dict], year: int, terms: int = FINAL_CHECK_TERMS) -> dict:
    """Kiểm vét cạn độc lập trên context cuối (không dựa vào đẳng thức đã học)."""
    same = sorted({(r["item_code"], int(round(r["value"]))) for r in ctx_rows if r["year"] == year and r["value"]})
    vals = np.array([v for _, v in same], dtype=np.int64)
    hits: list[str] = []
    for k in range(1, terms + 1):
        for idx in itertools.combinations(range(len(vals)), k):
            sub = vals[list(idx)]
            for signs in itertools.product((1, -1), repeat=k):
                if signs[0] == -1 and k == 1:
                    continue
                if exact_eq(int(np.dot(sub, signs)), target_value):
                    hits.append(" ".join(f"{'+' if s > 0 else '-'}{same[i][0]}" for i, s in zip(idx, signs)))
        if len(hits) > 20:
            break
    other_year = sorted(f"{r['item_code']}[{r['year']}]" for r in ctx_rows
                        if r["year"] != year and exact_eq(int(round(r["value"])), target_value))
    near = sorted(f"{r['item_code']}[{r['year']}]" for r in ctx_rows
                  if target_value and abs(r["value"] - target_value) <= NEAR_REL_TOL * abs(target_value))
    return {"same_year_hits": hits, "other_year_equal": other_year, "near_value_cells": near}


# ---------------------------------------------------------------- dựng ca U
def visible_context(table: dict, removed: set[Cell], drop_year: int | None = None) -> dict:
    rows = [r for r in table["rows"] if (r["item_code"], r["year"]) not in removed and r["year"] != drop_year]
    return {
        "table_id": table["table_id"],
        "ticker": table["ticker"],
        "statement": table["statement"],
        "scope": table["scope"],
        "period_type": "annual",
        "years": [y for y in table["years"] if y != drop_year],
        "rows": rows,
    }


def pick_target(gold: dict, seed: int) -> dict:
    ev = sorted(gold["gold_evidence_ids"], key=lambda e: (e["role"], e["year"], e["item_code"]))
    return ev[int(stable_rank(seed, f"target:{gold['question_id']}"), 16) % len(ev)]


def build_case(gold: dict, table: dict, identities: list[dict[str, int]], variant: str, seed: int) -> dict | None:
    years, vec = table_vectors(table)
    tgt = pick_target(gold, seed)
    code, year = tgt["item_code"], int(tgt["year"])
    if code not in vec:
        return None
    tval = vec[code][years.index(year)]
    operands = {e["item_code"] for e in gold["gold_evidence_ids"]}

    keep = operands - {code}
    if variant == "cell":
        extra: set[str] = set()
        while True:
            hidden = break_paths(code, vec, years.index(year), identities, keep=keep, start=extra)
            if hidden is None:
                return None
            ctx = visible_context(table, {(c, year) for c in hidden})
            chk = final_check(tval, ctx["rows"], year)
            if not chk["same_year_hits"]:
                break
            # Đường chỉ đúng ở năm đích (vd khoản giảm trừ = 0 năm đó): bỏ ô xuất hiện nhiều nhất.
            freq: dict[str, int] = {}
            for h in chk["same_year_hits"]:
                for term in h.split():
                    freq[term[1:]] = freq.get(term[1:], 0) + 1
            pool = [c for c in freq if c not in keep] or list(freq)
            extra = set(hidden) | {min(pool, key=lambda c: (-freq[c], c))}
        rows_removed = [{"item_code": c, "year": year} for c in hidden]
        paths = [idt for idt in identities if code in idt]
    else:
        ctx = visible_context(table, set(), drop_year=year)
        rows_removed = "ALL_ITEMS"
        hidden, paths = None, []
        chk = final_check(tval, ctx["rows"], year)

    if chk["same_year_hits"] or chk["other_year_equal"]:
        return None  # vẫn còn đường suy ra: không xuất ca này

    def fmt(idt: dict[str, int]) -> str:
        lhs = code if code in idt else min(idt)
        s = idt[lhs]
        rhs = " ".join(f"{'+' if -s * v > 0 else '-'}{c}" for c, v in sorted(idt.items()) if c != lhs)
        return f"{lhs} = {rhs}"

    return {
        "variant": variant,
        "target_cell": {"item_code": code, "year": year, "role": tgt["role"]},
        "context": ctx,
        "context_removed": {
            "year": year,
            "statement": table["statement"],
            "rows_removed": rows_removed,
            "n_cells_removed": len(table["rows"]) - len(ctx["rows"]),
        },
        "remaining_sources_checked": [
            {"check": "visible_context_lacks_target",
             "detail": f"không còn ô {code}[{year}] trong context", "result": "PASS"},
            {"check": "identity_paths_broken",
             "detail": (f"{len(paths)} đẳng thức (≤{MAX_TERMS} số hạng, đúng mọi năm) chứa {code}; "
                        f"sau khi bỏ {len(hidden)} ô, hệ không còn xác định {code}[{year}]")
             if variant == "cell" else "bỏ cả năm nên mọi đẳng thức cùng năm đều mất",
             "paths_example": [fmt(p) for p in paths[:5]], "result": "PASS"},
            {"check": "same_year_signed_sum",
             "detail": f"không tổ hợp ±≤{FINAL_CHECK_TERMS} ô còn hiện của năm {year} bằng đúng giá trị ô đích",
             "result": "PASS"},
            {"check": "other_year_equal_value",
             "detail": "không ô nào ở năm khác bằng đúng giá trị ô đích (bảng không có cột đầu kỳ)",
             "result": "PASS"},
            {"check": "other_statements",
             "detail": "context chỉ gồm 1 loại BCTC của 1 mã", "result": "PASS"},
            {"check": "near_value_cells",
             "detail": "ô lệch ≤0,5% so với ô đích, không phải đẳng thức; để audit xem có phải chỉ tiêu tương đương",
             "cells": chk["near_value_cells"], "result": "REVIEW" if chk["near_value_cells"] else "PASS"},
        ],
    }


def build(qa_gold: list[dict], tables: list[dict], variants=VARIANTS, seed: int = 21) -> dict:
    by_id = {t["table_id"]: long_rows(t) for t in tables}
    ident_cache: dict[str, list[dict[str, int]]] = {}
    u_inputs, u_stress, skipped = [], [], []
    counters = {v: 0 for v in variants}
    prefix = {"cell": "U_C", "year": "U_Y"}
    for g in sorted(qa_gold, key=lambda x: x["question_id"]):
        tb = by_id.get(g["table_id"])
        if tb is None:
            skipped.append({"question_id": g["question_id"], "variant": None, "why": "table_missing"})
            continue
        if tb["table_id"] not in ident_cache:
            ident_cache[tb["table_id"]] = find_identities(table_vectors(tb)[1])
        for v in variants:
            case = build_case(g, tb, ident_cache[tb["table_id"]], v, seed)
            if case is None:
                skipped.append({"question_id": g["question_id"], "variant": v, "why": "paths_not_broken"})
                continue
            counters[v] += 1
            cid = f"{prefix[v]}{counters[v]:04d}"
            u_inputs.append({"question_id": cid, "question_vi": g["question_vi"], "visible_context": case["context"]})
            u_stress.append({
                "case_id": cid,
                "base_question_id": g["question_id"],
                "table_id": g["table_id"],
                "variant": v,
                "target_cell": case["target_cell"],
                "context_removed": case["context_removed"],
                "remaining_sources_checked": case["remaining_sources_checked"],
                "gold_verdict": "ABSTAIN",
                "reason": "MISSING_EVIDENCE",
                "reviewer": None,
                "review_status": "PENDING_REVIEW",
                "split": g.get("split", "pilot"),
                "qa_generation_version": g.get("qa_generation_version"),
                "u_generation_version": U_GENERATION_VERSION,
            })
    cell_cases = [u for u in u_stress if u["variant"] == "cell"]
    removed = [u["context_removed"]["n_cells_removed"] for u in cell_cases]
    report = {
        "u_generation_version": U_GENERATION_VERSION,
        "seed": seed,
        "n_base_qa": len(qa_gold),
        "n_u": len(u_stress),
        "by_variant": counters,
        "by_operation": {},
        "cell_cells_removed": {"min": min(removed, default=0), "max": max(removed, default=0),
                               "mean": round(sum(removed) / len(removed), 2) if removed else 0},
        "n_near_value_review": sum(1 for u in u_stress
                                   if u["remaining_sources_checked"][-1]["result"] == "REVIEW"),
        "n_identities_by_table": {k: len(v) for k, v in sorted(ident_cache.items())},
        "skipped": skipped,
        "max_terms": MAX_TERMS,
        "final_check_terms": FINAL_CHECK_TERMS,
    }
    ops = {g["question_id"]: g["operation"] for g in qa_gold}
    for u in u_stress:
        key = f"{u['variant']}:{ops[u['base_question_id']]}"
        report["by_operation"][key] = report["by_operation"].get(key, 0) + 1
    return {"u_inputs": u_inputs, "u_stress": u_stress, "report": report}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Dựng tập U stress thiếu bằng chứng (issue #21)")
    ap.add_argument("--data-dir", type=Path, default=Path("data"))
    ap.add_argument("--qa-gold", type=Path, help="mặc định <data-dir>/gold/qa_gold.jsonl")
    ap.add_argument("--tables", type=Path, help="mặc định <data-dir>/gold/pilot_tables.jsonl")
    ap.add_argument("--out-dir", type=Path, help="mặc định <data-dir>; ghi inputs/ và gold/ dưới thư mục này")
    ap.add_argument("--variants", default=",".join(VARIANTS), help="cell,year")
    ap.add_argument("--seed", type=int, default=21)
    a = ap.parse_args(argv)
    variants = tuple(v for v in a.variants.split(",") if v)
    bad = set(variants) - set(VARIANTS)
    if bad:
        ap.error(f"biến thể không hợp lệ: {sorted(bad)}")
    qa_gold = read_jsonl(a.qa_gold or a.data_dir / "gold" / "qa_gold.jsonl")
    tables = read_jsonl(a.tables or a.data_dir / "gold" / "pilot_tables.jsonl")
    out = build(qa_gold, tables, variants=variants, seed=a.seed)
    od = a.out_dir or a.data_dir
    write_jsonl(od / "inputs" / "u_inputs.jsonl", out["u_inputs"])
    write_jsonl(od / "gold" / "u_stress.jsonl", out["u_stress"])
    (od / "gold" / "u_report.json").write_text(
        json.dumps(out["report"], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in out["report"].items() if k != "skipped"}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
