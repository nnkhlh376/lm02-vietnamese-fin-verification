# Paper: ACL Short Paper (LM02 / H8)

Final report in the course format: **ACL Short Paper, English, at most 4 pages of main content**; references, Limitations and Appendix do not count. Submitted as PDF. Do not change font, font size, margins or spacing (course requirement, section III).

`acl.sty` and `acl_natbib.bst` are copied **unchanged** from https://github.com/acl-org/acl-style-files (commit `d5adc82`, 2026-06-29). Do not edit them.

## Build

```powershell
cd paper
latexmk -pdf main.tex     # main.pdf
latexmk -c                # remove build files
```

On Overleaf: zip the `paper/` folder and upload it as a new project. Use the pdfLaTeX compiler.

Vietnamese text uses the T5 encoding only inside `\vi{...}` (italic, for quoted wording) and `\viname{...}` (author names). Everything else stays T1, as in the template. Writing Vietnamese characters outside these macros gives broken accents.

## Who writes what (plan v7)

| File | Owner | Content |
|---|---|---|
| `sections/abstract.tex`, `introduction.tex`, `problem.tex`, `conclusion.tex` | Linh | problem, RQs, contributions, conclusion; course items 8 and 9 are the last two appendices (`app:summary`, `app:release`) in `appendix.tex` |
| `sections/method.tex` | Linh (4.1–4.4), Long (implementation sentence in 4.4) | v0.5 (02/01): §4.5 folded into §4.4 in the page cut |
| `sections/introduction.tex`, `problem.tex` | Linh | draft v0.2 (26/12) |
| `sections/related_work.tex`, `results.tex` | Trang | |
| `sections/experimental_setup.tex` | Nhân (data), Long (models, config), Trang (metrics) | data part v0.4 (01/01), cut for the page limit |
| `sections/limitations.tex`, `appendix.tex` | everyone | |
| `references.bib` | everyone | prefer the official ACL Anthology BibTeX |

## Notes on the Method draft (17/12/2026)

- **Length.** The draft is about 1.6 pages; the target is about 0.9. When the paper is assembled, move the full reason-code list and the tolerance rule to the Appendix and shorten §4.5.
- **Attribution** (PROJECT_CONTEXT §0 item 12, §2.1):
  - The three-way verdict, the idea of the checks and re-executing the candidate's program come from FinVerify.
  - Fixing the formula independently of the answer comes from VeriFin.
  - Do not call P1 a new framework.
- **Not merged yet.** The text describes FORMULA_POLICY v1.3 (#64, merged) and the Formula check of #62 (in review). If the policy changes, update §4.4–4.5.
- **TODO:**
  - Figure 1, the pipeline (from seminar slide 11), as `figures/p1_pipeline.pdf`.
  - Affiliation and e-mail.
  - The dataset citation (Nhân, PR #69).

## Notes on Introduction and Problem (18/12/2026)

- **Sources.** PROJECT_CONTEXT §1, §2, §2.1, §3.1, §5, §6, §11 and FORMULA_POLICY v1.3 §1–3, §5, §7. Claims about VeriFin, FinGround and FinVerify follow PROJECT_CONTEXT §2.1; re-check them against the papers when Related Work is written (Trang).
- **Example (Table 1).** Hypothetical values (PROJECT_CONTEXT §2). The four candidates were run through P1 (#62) and B2 on 18/12: A ACCEPT; B REJECT `WRONG_FORMULA_DENOMINATOR`; C REJECT `WRONG_OPERAND_ITEM`; D ABSTAIN `MISSING_EVIDENCE`. B2 accepts B and C, which the Introduction states.
- **No results claimed.** RQ2 is stated as a hypothesis. Add one sentence with the main finding after E1 (TODO at the end of the Introduction).
- **Open TODOs in the text:** generator models (Long, #14/#60); keep "spot checks against the published reports" only if the PDF spot check of #20/#70 is done.
- **Length.** Introduction about 1 column, Problem about 0.9 column. With Method at 1.6 pages the main text will exceed 4 pages: cut when assembling (candidates: the contribution list, the Problem constraints paragraph, Method §4.5).

## Notes on Introduction and Problem v0.2 (26/12/2026)

- **Checked against the code.** Table 1 was re-run with P1_v1.0 and B2_v1.0. P1: A ACCEPT, B REJECT `WRONG_FORMULA_DENOMINATOR`, C REJECT `WRONG_OPERAND_ITEM`, D ABSTAIN `MISSING_EVIDENCE`. B2 accepts A, B and C, as the Introduction states.
- **Changes from v0.1:**
  - P1 is introduced as following FinVerify's verdicts and checks (PROJECT_CONTEXT §0 items 12–13).
  - B1 sees the same table.
  - The ablation runs on DEV (plan v7 §5.2).
  - The data contribution gives the counts of #83: 168 QA, 28 companies, split by company.
  - The Problem section states that a null answer is rejected (`NO_ANSWER`) and that the U set never yields ACCEPT.
- **Open TODOs:**
  - Who read the PDF values: an LLM that saw the source values, so the first read is not blind (#83, #82). The blind re-read of the TEST cells is done (#31, #96: GPT-6.2 Sol, 141/141 agree). Make the first contribution match Experimental Setup.
  - The generator names for the DEV/TEST runs (Long).
  - The main finding after E1.

## Notes on Experimental Setup, data part (30/12/2026)

- **Counts** come from the G2 data on `main` (#83, split v1.1, 168 QA). If a table is removed or the QA set grows, update Table "Dataset by split", the numbers in "Source and tables" and "Verification", and the ticker lists in the Appendix.
- **Red text** (`\pending{...}`) is not final. The blind re-read of the TEST cells by a second model (#31, condition 2) is done and written in (GPT-6.2 Sol, 141 cells, none disagreed; #96). The first read (Claude) saw the source values, so the text must not call it blind or manual. Before submission, `grep -rn '\\pending{' paper/sections` must find nothing (see the note of 30/12 below).
- "Generators and configuration" (Long) and "Labels and metrics" (Trang) are placeholders with pointers to their sources.

- **Cut of 01/01/2027 (v0.4).** Selection rules, excluded items, sign, the two-way gold computation, the identity counts and the match tolerance moved to the Appendix "Data details and sources". Kept in the main text: size, independence of the gold, both LLM readings of the reports, the split and U. If a count changes, update both places.

## Notes on Limitations, Abstract and Conclusion (30/12/2026)

- **Limitations v0.1** (owner: everyone). Every claim was checked on `main` (`29ef8b2`); the sources are in the comment at the top of `limitations.tex`. Two facts come from running code on inputs only, with no gold and no verifier run on TEST:
  - the Question Specification returns no `SPEC_UNKNOWN` on the 72 DEV questions;
  - no question of the 168 names a reporting scope, and every table's scope is known, so the scope part of the Period/Scope check never fires on G2.
- **Abstract and Conclusion** are skeletons: the sentences without results can stay, and the red ones wait for E1, E3 and U. The candidate directions for future work are listed in a comment in `conclusion.tex`, each with the result that would justify it. Keep only those the results support (course item 7).
- **Summary of the Proposed Method** (course item 8) is a draft; credits as in Method.
- **`\pending`** is now defined in `main.tex`, so every section can use it; the `\providecommand` in `experimental_setup.tex` is then a no-op. Before submission, `grep -rn '\\pending{' paper/sections` must find nothing: comments write `\pending` without a brace so they do not match.
- **Length.** With Results and the two Experimental Setup placeholders still empty, the main text already reaches the middle of page 5 (about 4.5 pages). Results need about 1 page, so about 1.5 pages must be cut when the paper is assembled.

## Notes on the Introduction and Problem cut (31/12/2026)

- **Introduction v0.3:** from about 620 to about 490 words (after the review of #95: XBRL, accounting identities in contribution (i)).
  - The contributions are three and inline: the comparison and the error analysis are merged.
  - The details on VeriFin, FinGround and FinVerify are left to Related Work.
- **Problem v0.3:** from about 540 to about 470 words, Table 1 included.
  - Input and Output are merged; Constraints is folded into them and into Validity; Scope is shorter.
  - No rule changed.
- **Effect:** the whole PDF goes from 8 to 7 pages, and Method now starts in the middle of column 2 on page 2. With Results still empty, the main text ends around the top of page 5, so Results and the remaining sections must fit in about one page.

## Notes on the Method cut (01/01/2027)

- **Method v0.4:** prose from about 790 to about 650 words (figure unchanged); Experimental Setup now starts on page 3. Nothing about the method changed. Dropped from the main text because Appendix A or B already has them: the codes `UNDEFINED_BASE_ZERO`, `WRONG_UNIT_TYPE`, `NO_ANSWER`, `PROGRAM_NOT_GROUNDED` by name, the tolerance values, the "B so với A / từ A đến B" rule and the `(c-b)/b x 100` example.
- **Implementation (4.5)** is untouched, so #94 (Long) still applies.
- **Introduction, contribution (i):** the TODO after #31 is resolved: the report values were read by an LLM, and the TEST cells a second time by another LLM blind to the source values (#96), as in Experimental Setup.

## Notes on the page cut (02/01/2027)

- **Rule:** the course allows the Appendix for prompts, data examples, detailed results and experimental setup, not for content that belongs in the main text. So the cut only moves setup details and removes repetition; no rule, number or credit is dropped.
- **Moved to the Appendix:**
  - Appendix C (data): the model names of the two PDF passes, the reasons for dropping the three companies, questions by operation (two rows of Table 2).
  - Appendix D `app:gen` (new, Long): generator context and output limit, `num_batch`, retries, the output-budget rule; judge context, output limit and the rest of its prompt.
  - Appendix E `app:labels` (new, Trang): the full labelling and audit rules.
  - Appendix F `app:results` (new, Trang): Table 4 (E3) and the numeric-only table.
- **Repetition removed:** the worked example in the Introduction (now one sentence pointing to Table 1); the verdict rules in Method 4.1 (they are in Problem, Validity); the B1 paragraph in 5.3 (merged into 5.2); §4.5 Implementation (folded into 4.4); Summary of the Proposed Method tightened, credits unchanged.
- **Effect:** the main text, course items 8 and 9 included, went from about 5.5 to about 4.9 pages, with Results still holding placeholders. About 1 page more must go, plus room for the filled Results (about 1.5 columns with Table 3).
- **Page limit decided (02/01/2027):** the lecturer did not answer, so the team follows the ACL short-paper rule: 4 pages of content; references, Limitations and the Appendix do not count, and the paper must be understandable without the Appendix. Tables and figures in the main text count.
- **Second pass (same day, same rule):**
  - Course items 8 (Summary) and 9 (Data link) are not ACL sections: they are now Appendices G and H, and the Conclusion points to H in one sentence.
  - Method: parser keywords and codes, formula matching (N, k, code mapping), executor operations and the E3 groups moved to Appendix B; 4.2–4.4 keep one sentence on each.
  - Experimental Setup: Table 2 (with its operation rows back) and the construction of U moved to Appendix C, bootstrap settings to Appendix F; the split sizes stay in the text.
  - Kept in the main text, because the paper must read without them: Table 1 (example), Figure 1, Table 3 (E1), the B1 and audit procedure, the metric definitions, the analysis.
  - Effect: the main text ends at the bottom of column 1 on page 5 (about 4.5 pages), with Results still holding placeholders. About 1.5 columns more must go once Results are filled.
- **Review of #111 (Trang, same day):**
  - Course III.2.5 asks for the procedure *and* the criteria of human evaluation and LLM-as-a-judge in the main text. Two criteria moved back: how B1's reason codes combine into a verdict (§5.2) and when a right number without evidence is accepted in the audit (§5.3). Appendices D and E keep the full rules.
  - Why items 8 and 9 stay as Appendices G and H: the course lists them as main content, but the ACL rule gives no room for two more sections in 4 pages. The main text still carries both in short form: the first sentence of the Conclusion summarises the method, and its last sentence gives the repository URL and the Drive link. The lecturer was asked and did not answer.
