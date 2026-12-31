"""Test cho src/data/g2_blindread.py (#31, điều kiện 2): phiếu không lộ số, kết quả ghim bằng hash."""

import csv
import hashlib
import json
from pathlib import Path

import pytest

from src.data import g2_blindread as br

ROOT = Path(__file__).resolve().parents[1]
G2 = ROOT / "data" / "gold" / "g2"
REPORT = json.loads((G2 / "pdf_blindread_report.json").read_text(encoding="utf-8"))


def _rows(path):
    with open(path, encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def _ref(cid="A#1", value=1_234_567_000.0, printed="1.234.567", unit="nghìn"):
    return {cid: {"check_id": cid, "value_A_vnd": str(value), "pdf_value_as_printed": printed,
                  "pdf_unit": unit}}


def _blind(cid="A#1", printed="1.234.567", unit="nghìn"):
    return {"check_id": cid, "pdf_value_as_printed": printed, "pdf_unit": unit}


def test_form_columns_carry_no_values():
    assert not any(k in c for c in br.FORM_COLS for k in br.LEAKY if c != "pdf_url")
    with open(G2 / "pdf_blindread_form_test.csv", encoding="utf-8") as fh:
        header = next(csv.reader(fh))
    assert header == br.FORM_COLS


def test_committed_form_is_rebuilt_from_repo_data(tmp_path):
    out = tmp_path / "form.csv"
    assert br.main(["form", "--out", str(out), "--checks", str(G2 / "pdf_spotcheck_done.csv"),
                    "--tables", str(G2 / "tables_verified.jsonl"),
                    "--split", str(ROOT / "data" / "splits" / "g2_ticker_split.json")]) == 0
    assert out.read_bytes() == (G2 / "pdf_blindread_form_test.csv").read_bytes()
    form = _rows(out)
    assert len(form) == REPORT["n_cells"]
    assert len({r["ticker"] for r in form}) == REPORT["n_tickers"]
    assert len({r["pdf_url"] for r in form}) == REPORT["n_pdfs"]
    test = set(json.loads((ROOT / "data" / "splits" / "g2_ticker_split.json").read_text("utf-8"))["TEST"])
    assert {r["ticker"] for r in form} <= test
    assert not {"BKC", "VFG"} & {r["ticker"] for r in form}  # bảng đã loại


def test_prompts_list_every_cell_once_and_no_value():
    form = _rows(G2 / "pdf_blindread_form_test.csv")
    checks = {r["check_id"]: r for r in _rows(G2 / "pdf_spotcheck_done.csv")}
    text = "".join(br.prompts(form).values())
    for f in form:
        assert text.count(f"| {f['check_id']} |") == 1
        assert checks[f["check_id"]]["pdf_value_as_printed"] not in text


def test_committed_result_matches_report_hash_and_counts():
    raw = (G2 / "pdf_blindread_test.csv").read_bytes()
    assert hashlib.sha256(raw).hexdigest() == REPORT["blind_read_sha256"]
    form_raw = (G2 / "pdf_blindread_form_test.csv").read_bytes()
    assert hashlib.sha256(form_raw).hexdigest() == REPORT["form_sha256"]
    checks = {r["check_id"]: r for r in _rows(G2 / "pdf_spotcheck_done.csv")}
    want = [r["check_id"] for r in _rows(G2 / "pdf_blindread_form_test.csv")]
    res = br.compare(checks, want, list(csv.DictReader(raw.decode("utf-8").splitlines())))
    assert res["counts"] == REPORT["counts"]
    assert not res["duplicates"] and not res["unknown_ids"]


def test_cli_compare_exit_code(capsys):
    assert br.main(["compare", "--blind", str(G2 / "pdf_blindread_test.csv"),
                    "--form", str(G2 / "pdf_blindread_form_test.csv"),
                    "--checks", str(G2 / "pdf_spotcheck_done.csv")]) == 0
    assert "CONFIRMED 141" in capsys.readouterr().out


@pytest.mark.parametrize("blind, expected", [
    (_blind(), "CONFIRMED"),
    (_blind(printed="1.234.568"), "CONFIRMED"),            # trong một đơn vị in
    (_blind(printed="1.234.999"), "CONFIRMED"),            # trong 0,05%
    (_blind(printed="1.240.000"), "MISMATCH_A"),
    (_blind(printed="UNREADABLE"), "UNREADABLE"),
    (_blind(unit="xyz"), "BAD_INPUT"),
    (_blind(printed="(1.234.567)"), "MISMATCH_A"),         # sai dấu
])
def test_compare_statuses(blind, expected):
    assert br.compare(_ref(), ["A#1"], [blind])["status"]["A#1"] == expected


def test_compare_flags_disagreement_with_first_read():
    ref = _ref(printed="1.200.000")  # lượt Claude chép sai, nguồn A đúng
    assert br.compare(ref, ["A#1"], [_blind()])["status"]["A#1"] == "MISMATCH_CLAUDE"


def test_compare_missing_duplicate_and_unknown():
    res = br.compare(_ref(), ["A#1"], [_blind(cid="B#9"), _blind(cid="B#9")])
    assert res["status"]["A#1"] == "MISSING"
    assert res["duplicates"] == ["B#9"] and res["unknown_ids"] == ["B#9"]
