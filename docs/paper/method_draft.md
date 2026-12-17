# Method (draft for the ACL short paper, issue #19)

Status: **draft v0.1, 17/12/2026** · Owner: Linh (method idea); Long adds the Implementation paragraph (§3.7) · Source of truth: `docs/FORMULA_POLICY.md` v1.3 and `src/verifiers/`. Target length in the paper: about 0.9 page.

Section numbers below assume Method is §3 of the paper.

---

## 3 Method

### 3.1 Task and verdicts

Each instance is a Vietnamese question *q* over one logical table *T*. *T* is one company, one statement type and one scope, with several fiscal years; every cell is addressed by `(item_code, year)`. A generator LLM returns a candidate *c* with four parts:
- a numeric answer with its unit and scale;
- the cells it cites as evidence;
- a calculation program, i.e. an expression tree over cell references;
- a short explanation.

A verifier receives only *(q, T, c)*; gold answers, formulas and labels are never visible to it. It returns **ACCEPT**, **REJECT** or **ABSTAIN** together with reason codes. We follow the three-way principle of FinVerify (Guan et al., 2026):
- REJECT when a violation is proven;
- ABSTAIN when an essential condition cannot be verified from *T*;
- ACCEPT only when every applicable check passes.

Codes combine by the precedence REJECT > ABSTAIN > ACCEPT, and every code found is reported.

We distinguish three levels of verification:
1. the **calculation** is right: the program yields the stated number;
2. the **evidence** is right: the operands are real cells of the requested item, period, scope and unit;
3. the **formula fits the question**: the operation and the role of each operand match what the question asks.

The calculation-only baseline B2 checks level 1 only; the proposed verifier P1 checks all three.

### 3.2 Overview of P1

P1 first maps the question to a **Question Specification**, then runs five checks against it:
- Evidence;
- Period/Scope;
- Formula;
- Calculation;
- Unit/Scale.

Every check is deterministic and reads only *(q, T, c)*. Figure 1 shows the pipeline.

*[Figure 1 (to draw): question + table metadata → Question Specification → {Evidence, Period/Scope, Formula (Formula Registry), Calculation (safe executor), Unit} → verdict aggregation → ACCEPT / REJECT / ABSTAIN + reason codes.]*

### 3.3 Question Specification

A rules-first parser turns the Vietnamese question and the table's metadata into a structured specification. The metadata are the ticker, statement, scope, years and item names; the parser never sees cell values. The specification contains:
- the operation, one of four in scope: lookup, difference, growth or share/margin;
- the required operands, each with a role (`value`, `base`/`compare`, or `part`/`whole`) and an `(item, year)` pair;
- the requested scope, direction (increase/decrease), output unit and scale.

Operations come from Vietnamese keywords:
- "tăng/giảm … %" is growth, and "tăng/giảm" without % is difference;
- "chiếm", "tỷ trọng" and "biên lợi nhuận" are share/margin.

Items are matched to table labels through a small alias lexicon that is extended on DEV only. Periods follow fixed conventions: "B so với A" and "từ A đến B" both give base = A and compare = B.

When an essential field is ambiguous, for example two years with no stated direction, the parser outputs UNKNOWN instead of guessing (code `SPEC_UNKNOWN`). Questions outside the four operations give `OUT_OF_SCOPE_OPERATION`, for example ratios with competing definitions such as ROE, CAGR or averages. Both lead to ABSTAIN.

### 3.4 Formula Registry and formula matching

The registry defines each operation by its roles and formula:

| Operation | Roles | Formula |
|---|---|---|
| lookup | value | *v* |
| difference | compare, base | *v_c − v_b* |
| growth | compare, base | *(v_c − v_b) / v_b* |
| share/margin | part, whole | *v_p / v_w* |

Share/margin is restricted to a fixed list of (part, whole) pairs.

Programs are compared with the registry formula **by meaning rather than by text**. The candidate's program is executed on *N* = 4 fixed pseudo-random assignments of values to its cells. It matches a formula if, for some assignment of its cells to the formula's roles, the ratio program / formula is the same constant *k* on every draw, with *k* = ±10ⁿ. This makes equivalent forms such as `(c−b)/b×100`, `100×(c−b)/b` and `c/b×100−100` one formula. The value of *k* and the role assignment then tell three kinds of error apart:
- **roles differ from the specification:** `WRONG_FORMULA_DENOMINATOR`, e.g. growth divided by the compare year;
- **k < 0:** `WRONG_FORMULA_ORDER` (base − compare), unless the question asks for a decrease;
- **|k| ≠ 1:** a scale slip reported as `WRONG_UNIT_SCALE`, or `WRONG_FORMULA_OPERATION` when no scale constant explains it.

A program that matches no formula is `WRONG_FORMULA_OPERATION`. Like VeriFin (Hall et al., 2026), the formula is fixed independently of the candidate's answer. The registry only decides which formula the question requires and whether the candidate's program computes it.

### 3.5 Evidence, Period/Scope, Calculation and Unit checks

- **Evidence.** The cells the program uses must exist in *T* and belong to the required items. A matching number alone never counts as support, so a value copied from the wrong row is rejected (`WRONG_OPERAND_ITEM`, `EVIDENCE_NOT_FOUND`). If a required cell is absent from *T* or has no value, the check reports `MISSING_EVIDENCE` (ABSTAIN). Independent errors that remain provable are still reported, so they still lead to REJECT.
- **Period/Scope.** A required item taken from a year the question does not ask for is `WRONG_PERIOD`. A known mismatch between the table's metadata and the question is REJECT; unknown metadata is ABSTAIN (`METADATA_UNKNOWN`) and is never assumed correct.
- **Calculation.** A safe executor evaluates the program over the visible cells only:
  - the only operators are + − × ÷ and negation;
  - the tree is limited to depth 10 and 20 leaves;
  - division by zero, non-finite values and unit-incompatible operations are rejected.

  The executor tracks a dimension (money, per-share, ratio) and a scale. Multiplying a ratio by 100 converts it to percent once, while a leftover factor is treated as arithmetic, so a double ×100 is caught. Constants must be 100 or a scale factor (10³, 10⁶, 10⁹); the only exception is the "ratio − 1" form of growth. Any other number copied into the program is not grounded (`PROGRAM_NOT_GROUNDED`, ABSTAIN).

  The stated answer must match the result within a fixed tolerance:
  - **percentages:** ±max(0.1, min(*h*, 0.5)) points, where *h* is half a unit of the last digit written;
  - **money:** ±0.5% relative.

  P1 also checks the sign of the answer against the direction asked. A "decrease" question requires a real decline in the data.
- **Unit/Scale.** The claimed unit type and scale must match the specification, e.g. "tỷ đồng" is 10⁹ VND. An answer off by an exact scale factor is `WRONG_UNIT_SCALE`, not a calculation error, so that one error yields one code.

A required base or whole equal to 0 makes growth or share undefined (`UNDEFINED_BASE_ZERO`, ABSTAIN). A candidate without a numeric answer is REJECT (`NO_ANSWER`).

### 3.6 Baselines and ablations

All verifiers read the same frozen candidate cache and the same input *(q, T, c)*:
- **B0** accepts every candidate.
- **B1** is an LLM-as-a-Judge prompted in Vietnamese. It receives the same visible table as P1, which addresses the missing-evidence limitation of the judge in FinVerify.
- **B2** runs the same safe executor and tolerance as P1. It accepts whenever the candidate's own program reproduces its answer, so a growth rate divided by the wrong year is accepted. B2 also compares magnitudes only, so it cannot detect a wrong direction.

The ablations, run on DEV, remove one group of checks each, with the same cache and metrics:
- **E3-A** removes Evidence and Period/Scope together, so only their combined effect is measured;
- **E3-B** removes Formula;
- **E3-C** removes Unit.

### 3.7 Implementation *(Long)*

*[To be written by Long: generator models and configuration, candidate cache and parser, B0/B1 setup, how P1 is run over the cache. Keep it to 3–4 sentences; details go in Experimental Setup.]*

---

## Ghi chú cho nhóm (không đưa vào paper)

**Nguồn tham chiếu.** Tóm tắt từng mục ở trên lấy từ đâu:
- §3.1–3.2: PROJECT_CONTEXT §2, plan v7 §1.4.
- §3.3: `question_spec.py`, FORMULA_POLICY §2.1 và §3.
- §3.4: `formula_registry.py`, `formula_check.py` (#62).
- §3.5: các check trong `src/verifiers/`, FORMULA_POLICY §4–§7.
- §3.6: PROJECT_CONTEXT §4.1 và §6.

**Ghi nguồn bắt buộc** (PROJECT_CONTEXT §0 mục 12, §2.1):
- Nguyên tắc verdict 3 lớp, ý tưởng các check và việc tính lại chương trình của candidate là **kế thừa FinVerify**.
- Công thức xác lập độc lập với đáp án là **ý của VeriFin**.

Không gọi P1 là "framework mới". Đóng góp của nhóm nằm ở:
- Question Specification tiếng Việt;
- Formula Registry với cách so khớp vai trò toán hạng;
- áp dụng cho BCTC Việt Nam với đánh giá có kiểm soát.

**Còn phụ thuộc vào việc chưa merge:**
- §3.4 mô tả Formula check ở #62 (Draft).
- Hằng số `1`, phương án (b) và ô `null` theo FORMULA_POLICY v1.3 (#64, chờ Trang review).
- Nếu nhóm đổi quyết định nào ở #64 thì sửa lại §3.4–3.5.

**Việc cần làm thêm:**
- [ ] Vẽ Figure 1. Có thể lấy sơ đồ từ slide 11 của seminar.
- [ ] Long viết §3.7.
- [ ] Trang xem §3.6: cách B1 nhận input, và E3 có khớp với thiết kế đánh giá không.
- [ ] Rút gọn khi ghép vào paper 4 trang. Có thể đưa bảng reason code đầy đủ và quy tắc dung sai xuống Appendix.

**Ước lượng độ dài:** khoảng 1.200 từ (tính cả bảng và tên code), dài gấp đôi mức cho phép. Bản cuối trong paper nên còn khoảng 550–650 từ cộng Figure 1 và bảng registry.
