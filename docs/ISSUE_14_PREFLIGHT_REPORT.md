# Issue #14 preflight report

**Final technical verdict for preflight.** The completed `gen_pilot_v2` full-roster trial passed at 24,576 context and 1,024 output tokens in Prompt-JSON mode. The frozen records verify 40 unique assignments and 40 `OK` responses, including 38 numeric answers and two structured abstentions. Both models passed the runtime, overflow, cold-repeat and output-headroom checks. This is an in-sample engineering result. The student confirmed team acceptance of the tested configuration, and contemporaneous historical trial authorization remains undocumented. Claude Code’s targeted re-review returned **ACCEPT WITH CONDITIONS**. The reviewed enablement is applied under separate preparation authorization. The genuine run awaits the committed revision, green CI and a trusted launch registry. [Finalization approval](ISSUE_14_D05_DECISION_PROPOSAL.md#official-launch-finalization-approval) · [Controlled launch](ISSUE_14_OFFICIAL_LAUNCH.md)

## Evidence and reproducibility

**Local evidence.** Links under `../outputs/` refer to gitignored files on the verification workstation. Git and PR checkouts exclude them.

The synchronized worktree is `C:\HCMUS\NLP\Final\lm02-issue14-upstream`, branch `long/14-upstream-review`, baseline `ac9d2bf`. On 15 December 2026 (Vietnam time), the review matched the saved verification receipts to the entire preflight cache inventory and reopened all **20 frozen runs and 60 manifest-listed files**. This covers 12 v1 runs, six v2 targeted runs and two v2 roster runs. The 22 receipts refer to 20 distinct manifests because the Qwen gate receipt appears in three session folders. The cache loader checked the recorded digests, manifest identity, assignments, attempts and outcomes. The review replayed the parser over the frozen responses and recalculated the metrics below. The failed and stopped runs and repeated probes remain in the inventory. The saved digests verify integrity against the local receipts. D-10 owns trust and distribution across machines. PowerShell summaries and GPU samples supplement the frozen artifacts. [V1 local session](../outputs/preflight/20261214-202329-876/) · [V2 targeted local session](../outputs/preflight/20261215-001930-5673378-gen_pilot_v2/) · [V2 full-roster local session](../outputs/preflight/20261215-010448-1386537-v2-roster/)

| Item | Recorded setting |
| --- | --- |
| Runtime | Python 3.11.9, Ollama 0.40.22, NVIDIA GeForce RTX 5070 Ti Laptop GPU, 12,227 MiB reported, driver 591.59. |
| Approved generators | `qwen3.5:9b` at `sha256:56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90` and `gemma4:e4b-it-q4_K_M` at `sha256:dc35e8d9c6061baa6f0fa870975ab6932e2542b579b13ea0f199fa4bb7300c9c`, both Q4_K_M. |
| Inference | Temperature 0, seed 20261209, `think=false`, `stream=false`, `truncate=false`, `shift=false`. One resident model and one parallel request. The server default stays 8,192 and each experiment sends its explicit `num_ctx`. The runner records model defaults and checks effective context and placement. |
| Evidence and parser | Visible dataset `pilot_pr52_01398f3184e7`, source SHA-256 `e70b6bafc8a9fa8fd945b0b0a29e003eeb46c7f8c252605bfc8456eb112d7a4a`, 20 inputs with the accepted 4/4/4/8 operation mix, parser/3. Source A only, with unverified scope. |
| Prompt identities | v1 `sha256:f33a900fcd4df5a2f39f6b7b2026d258a39679d9d9e5408cc3ce24ae6efc6698`. v2 `sha256:40e7d9b1d64631ba7aad717b70eee21c6894a49d5322e4822ccefea09cc01cda`. All 20 question IDs, input hashes and visible user messages match across versions. Each rendered message hash changed with the system prompt. The full-roster assignment hashes are v1 `sha256:81b4f40466c2caf06174d4400569a5129c4a821aae8c4341aaea73b2de1dba48` and v2 `sha256:001d4abb75ca8fa4c70c8cf5786dc8e89898805b17bdb2d5a0ac6772f25f0e89`. |

| Verified v2 frozen run | Manifest SHA-256 |
| --- | --- |
| `20261215-010448-1386537-qwen-v2-roster` | `sha256:c3baacac563f87bfc43dd0f63a37a82e126109ff45f4dcccb763110f598decc6` |
| `20261215-010448-1386537-gemma-v2-roster` | `sha256:f73db29941aefdea0bff830248ac25d0f9c94c4b84853e4d309e8b38e22a01cb` |

Each v2 run covers the same complete ordered 20-question roster. Both cite and pass the `QA_P0016` gate at `sha256:f70260137885b65ea2901728e6b4bcd153d83b1450049861011bf64561009a3d`. For each model, the v1 and v2 configurations and recorded host metadata match, including the model digest, advertised defaults and template digest. The study used only the approved visible pilot inputs, with no gold, label or TEST data consulted.

## Matched v1 and v2 full-roster results

Both runs of each prompt used Ollama 0.40.22, 24,576 context, 1,024 output tokens and Prompt-JSON. The v1 comparator manifests are pinned at `sha256:718294667dc4aeb0f8030d47947f2cb1ad44d81ec1f924043520ff321ccc6b95` for Qwen and `sha256:38fa7d98f0d340140bda03c4c26ffb648bcf3aa01b4d3a2f8e2f20350ae636cb` for Gemma.

| Prompt and model | `OK` / assigned | `SCHEMA_INVALID` | Numeric answers | Structured abstentions | Cell-reference trees | Constant-only trees | Null expressions among `OK` | Unparsed |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| v1 Qwen | 18/20 | 2 | 18 | 0 | 4 | 14 | 0 | 2 |
| v1 Gemma | 11/20 | 9 | 11 | 0 | 0 | 10 | 1 | 9 |
| **v1 overall** | **29/40** | **11** | **29** | **0** | **4** | **24** | **1** | **11** |
| v2 Qwen | 20/20 | 0 | 18 | 2 | 18 | 0 | 2 | 0 |
| v2 Gemma | 20/20 | 0 | 20 | 0 | 20 | 0 | 0 | 0 |
| **v2 overall** | **40/40** | **0** | **38** | **2** | **38** | **0** | **2** | **0** |

`EMPTY`, `PARSE_ERROR`, `TRUNCATED`, other null-answer responses, missing responses and unattempted slots were all zero in the four matched runs. The 11 v1 failures were all `SCHEMA_INVALID / EXPR_NOT_ALLOWED` on `expression`. Qwen had one bare and one parenthesized bare `code|year` violation. Gemma had five bare `code|year` violations, two of them parenthesized, and four `code[year]` violations. All 11 rejected responses had a raw numeric `answer` field, which the parser did not admit. The one v1 `OK` null expression belongs to a Gemma response with a numeric answer. The two v2 abstentions were Qwen `QA_P0004` and `QA_P0015`.

The pilot was used during prompt development. The syntax refinement was guided by pilot failures and tested on selected pilot questions before reusing the same 20 questions for the roster. The increase from 29/40 to 40/40 is an **in-sample engineering result**, and repeating the official pilot would still use seen questions. Freeze the approved prompt before DEV. The first out-of-sample structural-validity measurement comes from the separately assigned DEV company roster. Under the project company-split policy, exclude all ten pilot companies from TEST (**CAP, PVC, FRT, TDP, SMC, THT, HAH, PGN, ADC and VRE**). D-13 owns the split and eligibility record. Every rendered DEV prompt must pass cold input-budget verification for both models with the full output reserve, confirmed effective context and explicit overflow protection before DEV execution. The pilot maximum gives no guarantee about DEV lengths.

Constant-only programs decreased from 24 to zero and parsed cell-reference programs increased from 4 to 38. Under v2, Qwen also gave two incorrect abstentions. The observed error mix changed, including how copied or calculated values can disagree with a reference-based program. Retain **answer-program inconsistency** as a natural error category alongside wrong operands, periods, evidence, units, scales and unwarranted abstentions. B2 on a reference tree checks arithmetic agreement between answer and program. Evidence fidelity and financial correctness need separate evaluation. The matched comparison supports a syntax improvement on this roster, while the v2 syntax wording or example causing either individual abstention or semantic error is a hypothesis. Structural validity establishes neither financial correctness nor evidence grounding. These trials are outside the official denominator.

### Token counts, latency and sampled GPU use

Token columns show min / mean / median / max, followed by the total in parentheses. Prompt counts are cold Ollama `prompt_eval_count` values from actual rendered requests. Relative to v1, v2 adds 266 tokens to every Qwen prompt and 291 to every Gemma prompt.

| Prompt and model | Input tokens | Output tokens | Minimum context slack after reserving 1,024 | Minimum unused output tokens |
| --- | --- | --- | ---: | ---: |
| v1 Qwen | 3,840 / 11,053.40 / 10,860.5 / 18,600 (221,068) | 145 / 207.30 / 209.5 / 287 (4,146) | 4,952 | 737 |
| v1 Gemma | 4,221 / 12,144.80 / 11,952.5 / 20,418 (242,896) | 148 / 242.40 / 239 / 366 (4,848) | 3,134 | 658 |
| **v1 overall** | **3,840 / 11,599.10 / 11,055.5 / 20,418 (463,964)** | **145 / 224.85 / 211 / 366 (8,994)** | **3,134** | **658** |
| v2 Qwen | 4,106 / 11,319.40 / 11,126.5 / 18,866 (226,388) | 51 / 165.45 / 170.5 / 244 (3,309) | 4,686 | 780 |
| v2 Gemma | 4,512 / 12,435.80 / 12,243.5 / 20,709 (248,716) | 174 / 258.90 / 254.5 / 576 (5,178) | 2,843 | 448 |
| **v2 overall** | **4,106 / 11,877.60 / 11,334 / 20,709 (475,104)** | **51 / 212.18 / 208 / 576 (8,487)** | **2,843** | **448** |

Request latency is client-observed time per successful roster chat. The request sum excludes the synthetic guard and repeat. The frozen run duration spans `started_at` to `frozen_at`, covering both checks, inference, unloads and runner work through freeze. The overall rows sum sequential model runtimes and show the highest single-device memory use across the two runs.

| Prompt and model | Request seconds min / mean / median / max | Request seconds summed | Ollama `total_duration` summed (s) | Frozen run duration (s) | GPU samples | Peak / free at peak (MiB) |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| v1 Qwen | 10.68 / 14.73 / 14.13 / 21.12 | 294.64 | 294.50 | 380.97 | 1,416 | 7,088 / 5,139 |
| v1 Gemma | 12.78 / 16.84 / 16.64 / 23.44 | 336.75 | 336.52 | 444.02 | 1,604 | 5,272 / 6,955 |
| **v1 overall** | **10.68 / 15.78 / 15.94 / 23.44** | **631.39** | **631.02** | **824.99** | **3,020** | **7,088 / 5,139** |
| v2 Qwen | 8.76 / 12.09 / 11.21 / 16.26 | 241.88 | 241.74 | 292.77 | 1,114 | 7,078 / 5,149 |
| v2 Gemma | 10.96 / 12.94 / 12.76 / 15.59 | 258.77 | 258.60 | 340.31 | 1,243 | 5,272 / 6,955 |
| **v2 overall** | **8.76 / 12.52 / 12.69 / 16.26** | **500.66** | **500.34** | **633.08** | **2,357** | **7,078 / 5,149** |

Elapsed time from the first model's start through the second freeze, including the between-run gap, was 830.54 s for v1 and 635.03 s for v2. The latency difference is observational. The GPU samples are supplementary device-wide readings. The v2 sampling spans were 292.72 s and 340.33 s, with largest gaps of 0.57 s and 0.65 s, so peaks between samples remain possible.

### Technical gates

- Every roster request succeeded on the first attempt with HTTP 200 and `done_reason=stop`. There were zero backend or transport failures, retries, truncations or run-level stops in either 24,576 Prompt-JSON comparison. Failures from other configurations remain in their original runs.
- All 80 roster responses had effective context 24,576, zero cached prompt tokens, no thinking output and full placement reported by Ollama (`size_vram == size > 0`). Placement was consistent for each model across prompts. The device samples show at least 5,149 MiB free at the highest sampled v2 peak.
- All four runs rejected the synthetic oversized request with HTTP 400 `ContextRejected`. Both v2 runs cold-repeated `QA_P0001` with identical raw response bytes and prompt-token counts, with 4,135 input / 183 output tokens for Qwen and 4,544 / 291 for Gemma. Both v1 runs passed the same per-run repeat check. The repeat tests one question per run. The four distinct successful v2 target pairs also reproduced their frozen bytes and prompt counts in the roster, including the `QA_P0015` abstention.
- The cold repeat covered one short prompt per matched run, and three of the four reobserved target pairs used long prompts. Reproduction claims apply to the pinned prompt and configuration, Ollama 0.40.22, the recorded model builds and host, and those comparisons. In v1, Qwen output bytes differed from the 24,576 run on 5/10 common questions at each smaller context. Gemma differed on 11/20 at 32,768 despite the same input token counts. Cross-context, cross-host and cross-backend repeatability remain outside the verified scope.
- The largest rendered request was 20,709 tokens. With the full reserve, it used 21,733 out of 24,576. The longest response used 576 tokens, leaving 448, above the required 256. All four compared runs met that output-headroom rule.

## Historical v1 context and mode results

Both full Prompt-JSON scans at 24,576 and 32,768 passed runtime and output headroom. All trials reserved 1,024 output tokens. The smaller contexts produced explicit overflow rejections for all ten balance-sheet inputs per model. At each larger context, the same 11 model-question pairs failed the expression lexer. Each pair is counted once within its configuration.

| Context | Qwen OK / responses | Gemma OK / responses | Max output tokens Qwen / Gemma | Sampled peak VRAM MiB Qwen / Gemma |
| ---: | ---: | ---: | ---: | ---: |
| 8,192 | 9/10 | 10/10 | 287 / 291 | 6,668 / 4,952 |
| 16,384 | 9/10 | 10/10 | 287 / 291 | 6,940 / 5,112 |
| 24,576 | 18/20 | 11/20 | 287 / 366 | 7,088 / 5,272 |
| 32,768 | 18/20 | 11/20 | 287 / 505 | 7,342 / 5,192 |

At both larger contexts, Qwen measured 3,840–4,048 income-statement and 17,673–18,600 balance-sheet prompt tokens. Gemma measured 4,221–4,438 and 19,467–20,418 respectively. The smaller contexts account for 40 rejected assignments across four runs. These were explicit HTTP 400 context rejections. The completed v2 targeted probes recorded effective context and GPU placement. Sampled v2 peak VRAM comes from the full-roster session. [V1 matrix and sampling records](../outputs/preflight/20261214-202329-876/)

The v1 structured probes all used `QA_P0010`. Qwen passed at both larger contexts with 218 output tokens. Gemma at 24,576 looped inside the expression string and ended at the 1,024-token cap. At 32,768 it finished at 211 tokens with a trailing `100.` inside the expression. The generator lexer requires digits after a decimal point. The string-or-null schema cannot enforce the expression grammar. No v2 structured probe is present in this evidence. The accepted configuration uses Prompt-JSON plus deterministic validation. [Generator schema](../schemas/generator_output_schema.json) · [Parser](../src/generation/parse_output.py)

## Prompt refinement and targeted v2 results

The v1 parser rejected bare `code|year`, parenthesized bare references and `code[year]` before arithmetic evaluation. The v2 prompt clarifies literal square brackets and pipe and shows a synthetic JSON example. The accepted parser, evidence projection and scientific task stayed the same. Gemma moved from `SCHEMA_INVALID / EXPR_NOT_ALLOWED` on both targets under v1 to `OK` with structured cell references under v2. Qwen moved from `EXPR_NOT_ALLOWED` on `QA_P0015` under v1 to an `OK` abstention under v2. That result provides no positive syntax evidence for Qwen.

| Frozen run stamp and pair | Digest | Verified result |
| --- | --- | --- |
| `001930-5673378` Gemma `QA_P0010` | `sha256:3fda1732b349f37762eecfe607c47b424a33a7ee7654e956215779ee4511e741` | Guard failed, `no_truncation_guard_unconfirmed`. The QA slot is unattempted. |
| `001930-5673378` Gemma `QA_P0008` | `sha256:8c0dcb9d823b1a2ebd0b3f4377aa2722b2ae77015239f20da0d9c960c3773ab0` | `OK`, reference syntax pass, 20,403 input and 576 output tokens. |
| `002544-3474885` Gemma `QA_P0010` | `sha256:2c49ae38845574f7866b0fcc548a9102b46a9953a9eaf55a7e66f3c6e09712c0` | `OK`, reference syntax pass, 20,709 input and 295 output tokens. |
| `002635-0328291` Gemma `QA_P0010` | `sha256:02a248c03e009994320e3e886725928f1ac0b05bcf800eccf91418d25c198424` | Independent frozen run, same output bytes and counts as the preceding successful run. |
| `002635-0328291` Qwen `QA_P0015` | `sha256:133ac2b02ee6e0dc007258e826b772cb85afb1a1029bbcd96341465cbed51d91` | `OK` structured abstention, reference syntax fail, 4,108 input and 60 output tokens. |
| `004426-7830598` Qwen `QA_P0016` | `sha256:f70260137885b65ea2901728e6b4bcd153d83b1450049861011bf64561009a3d` | `OK`, cell reference present, explicit overflow rejection and cold repeat passed, 18,085 input and 137 output tokens. |

The first Gemma guard received HTTP 500. Its frozen error identifies a terminated llama-server process (exit `0xc0000409`) and a CUDA shared-object initialization failure. The underlying cause of the transient process failure is unresolved. The runner stopped before sending the pilot question. The later independent runs received explicit HTTP 400 context rejections on their synthetic guards and passed their cold repeats. The failed run and both successful retries are preserved and represent one Gemma/question pair. Across v2 there are four distinct targeted pairs and three syntax passes. The v2 full-roster runs completed without this backend failure. HTTP 500 is terminal under the approved transport policy. The [approved D-06 terms](ISSUE_14_OFFICIAL_LAUNCH.md#d-06-approved-policy) cover shortfalls, interruptions and authorized supersessions.

The `20261215-004908-2381261-v2-roster` session contains `pilot-inputs.json` and a verification receipt for the already-frozen `QA_P0016` probe. It has no roster request log, GPU sampler file, result receipt, corresponding run directory or recorded reason for stopping after verification. The interruption reason is **unknown**. The two completed roster manifests belong to the later `20261215-010448-1386537-v2-roster` session.

### Visible-context checks for the two abstentions

Qwen's `QA_P0004` response cited missing 2026 data while the question asked for PVC's 2025 total assets growth compared with 2024. The approved table has `bs_tong_tai_san` for both required years. The abstention depended on a year outside the question.

The approved PGN income statement includes `is_doanh_so_thuan` for **2024 at 221,001,048,262 VND** and **2025 at 126,408,647,638 VND**. The claim that 2024 revenue is missing is contradicted by the visible table. Qwen emitted a null answer and program, `UNKNOWN` unit and empty evidence. That is a structurally valid abstention with no grounded expression. Its missing-data justification is incorrect, and it supplies no numerical answer to score. The targeted syntax gate fails because there is no parsed cell reference. The response remains unchanged in the frozen cache.

For roster reporting, `structured_abstention` is an `OK` record with null answer and program, `UNKNOWN` unit, null scale and empty evidence. `other_null_answer` captures other `OK` null-answer records. `unparsed` and `no_response` track structural failures and missing responses separately. The same `QA_P0015` abstention recurred byte for byte in Qwen's full-roster run.

## Approved configuration

D-05 acceptance, as confirmed by the student, covers **Qwen3.5 9B and Gemma 4 E4B in Q4_K_M, Ollama 0.40.22, `gen_pilot_v2` at the pinned digest, 24,576 context, 1,024 maximum output tokens, temperature 0, seed 20261209, thinking disabled and Prompt-JSON with deterministic validation**. The recorded model parameters and server setup in the two verified manifests carry forward unchanged. Offline verification checked the actual preflight manifests and assignment identity against this lock. [Approval reference](ISSUE_14_D05_DECISION_PROPOSAL.md#approval-reference)

| Setting | Rationale and limit |
| --- | --- |
| Context 24,576 | This is the smallest tested shared context that fits all 40 selected pairs with the full output reserve. The 8,192 and 16,384 v1 scans rejected every balance-sheet input. The observed v2 maximum plus reserve is 21,733, leaving at least 2,843 tokens. The v1 32,768 scans preserved the same 11 syntax failures and demonstrated no need for extra context. Intermediate sizes and v2 at 32,768 were outside this experiment. |
| Output cap 1,024 | Every matched response ended normally. The longest v2 response used 576 tokens and left 448, clearing the 256-token policy margin. The v1 structured-output loop reached the cap under different decoding conditions. |
| Approved generator pair and backend | Both pinned Q4_K_M models completed all 20 slots with effective context 24,576, cold repeatability and measured GPU headroom on the recorded Ollama 0.40.22 host. The one historical CUDA initialization failure remains a reliability limitation. The verified successful retries and full roster give no technical reason to replace either generator. Repeatability beyond the sampled questions, hardware or backend version remains unverified. |
| Prompt v2 | The versioned syntax clarification keeps the same visible inputs and validation. Expression rejections fell from 11 to zero, while parsed references rose from 4 to 38. Keep the raw completions and preserve semantic errors for downstream study. |
| Prompt-JSON and deterministic validation | This is the mode that passed for both models and the entire roster. The v1 structured trials exposed a Gemma loop and invalid expression syntax. The schema admits strings and cannot by itself enforce expression grammar. There is no completed v2 structured-mode comparison. |

## Decisions and handoff to the genuine pilot

| Decision | Finalization status |
| --- | --- |
| D-05 | Student-reported approval of the exact tested configuration. The earlier acceptance of historical diagnostic evidence is recorded separately. Contemporaneous trial authorization remains undocumented. |
| D-06 | The finalization instruction explicitly approved at least 30 structurally valid unique pairs out of the fixed 40. Valid abstentions count and are reported separately. Keep failed and interrupted runs, preserve the transport policy, require authorization and provenance for supersession, and stop for team review on a shortfall. |
| D-07 | Student-reported approval, including explicit approval of the applied B2 admission patch. Preserve the natural error taxonomy and the existing calculation behavior. Executor overflow, normalized infinity and written-percent precision remain open. |
| D-08 | Student-reported approval. Existing verifier output contract and scope semantics are retained. Judge inference and selection remain with Issue #23. |
| D-10 | Student-reported approval. Keep raw completions, attempt bodies and caches local. The custodian, private channel, pre-registered run IDs and independently trusted launch digest remain operational handoff details. |
| D-13 | Student-reported approval. Retain the documented exclusion of the ten pilot companies from TEST and the separate DEV roster and input-budget checks. No additional split membership was supplied or consulted during this review. |

Controlled v2 admission and reconciliation passed offline verification. The detailed D-06 policy and preparation authorization are recorded, and the reviewed enablement is applied. Before student execution, obtain green CI for the exact commit, freeze the reviewed host and client environment, and have the custodian pre-register both IDs, pin the two approved manifests and independently distribute the registry digest. Reconciliation reports distinct structural and answer-form counts and preserves the supersession record. [Registry and launch procedure](ISSUE_14_OFFICIAL_LAUNCH.md)

## Independent review remediation

Reference: Claude Code, *Issue #14: Independent scientific and technical review*, 15 December 2026. Its reconstructed experimental results are retained.

| Finding | Confirmed cause or evidence | Remediation and status |
| --- | --- | --- |
| B1 — B2 legacy admission | The branch replaced `candidate_schema.json` with candidate/1.0. B2 previously read that single path for both generations. Baseline `ac9d2bf` passed 72/72 calculation tests, while the pre-fix branch failed 15 of them. | Applied the [reviewed B1 patch](../outputs/verification/issue14-finalization/B1-applied.patch) exactly. `read_candidate` now dispatches by candidate version after the existing leak check. Both versions pass admission tests. Executor overflow, normalized infinity and written-percent precision remain separate issues. |
| B2 — D-05 record | The experiment changed settings relative to Research V1.3. Contemporaneous trial authorization remains undocumented. | Recorded the [explicit student approval reference](ISSUE_14_D05_DECISION_PROPOSAL.md#approval-reference) and confirmed settings. The 20-manifest inventory remains part of the diagnostic evidence record. |
| M1 — In-sample result | The pilot informed the revision and was reused for measurement. | In-sample disclosure added. Freeze the accepted prompt before out-of-sample DEV and exclude the pilot companies from TEST under D-13. |
| M2 — Natural error mix | Constant-only programs fell from 24 to zero, cell references rose from 4 to 38, and both v2 abstentions used unsupported reasons. | Disclosed the observed change and the causal limit. Retained answer-program inconsistency in the proposed taxonomy and kept semantic scoring separate. |
| M3 — Admission and reconciliation | The legacy reconciler rendered v1 assignments and accepted a non-empty preflight hash without validating the approved v2 identity or requiring pre-registration. | Reverified the actual v2 preflight and assignment bindings, simulated registry admission, denial, supersession and reconciliation, and historical v1 compatibility. Both production CLI paths stopped before backend setup with the official gate disabled. |
| Minor findings and recommendations | Byte equality was sampled, the receipt-only session lacks a termination record, and earlier progress logs lack per-test detail. CUDA failure can recur. | Scoped repeatability to observed configuration and coverage, documented the unknown interruption, saved UTF-8 per-test logs, required DEV budget verification, and retained the D-06 shortfall and supersession decision. |

## Offline verification and changed files

At the non-interactive workflow checkpoint, the progress log recorded 124 passes on Python 3.11.9. That log lacks per-test names, so the exact case selection is unverified. Ruff, tracked and untracked whitespace checks and PowerShell syntax passed. The block verified the pinned `QA_P0016` artifact offline. A mocked run confirmed it stops on a failed technical gate and reports all 40 slots, including a missing response and structured abstentions, with peak VRAM from a stubbed sampler. All 18 frozen runs and their 54 manifest-listed files then verified offline. [Historical progress log](../outputs/verification/noninteractive-preflight-pytest.log)

At the preceding checkpoint, 92 targeted regressions passed. The full suite ran all 536 cases with 521 passing and 15 branch-introduced B2 legacy-admission failures. The earlier attribution to upstream was incorrect. [Targeted results](../outputs/verification/v2-roster-targeted.log) · [Full suite](../outputs/verification/v2-roster-full.log)

Before the B1 patch, the targeted remediation checkpoint recorded 535 passes and 15 branch-introduced B2 admission failures. The isolated B1 proposal passed 86 tests and the M3 subset passed 77. [Pre-fix full suite](../outputs/verification/issue14-remediation/current-full.txt) · [Isolated B1](../outputs/verification/issue14-remediation/B1-proposed-shadow.txt) · [M3 regressions](../outputs/verification/issue14-remediation/m3-regressions.txt)

After applying B1, the complete offline suite passed **552/552** on Python 3.11.9. The UTF-8 per-test log records the interpreter, work directory, `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1`, exact `pytest -vv` command and exit code. It covers the original B2 calculation tests, admission for both candidate versions, v1 cache compatibility and v2 registry checks. Ruff, whitespace and PowerShell syntax checks passed. [Final full suite](../outputs/verification/issue14-finalization/full-offline-pytest.txt)

Finalization changed `src/verifiers/calculation.py`, `tests/test_issue14_sync.py`, this report, `docs/ISSUE_14_PHASE_B.md` and `docs/ISSUE_14_D05_DECISION_PROPOSAL.md`. The existing M3 changes in `src/generation/run_generation.py`, `src/generation/cache.py` and `tests/test_generation_phase_b.py` were carried forward unchanged. The approved and applied patches have the same SHA-256, and the original calculation tests are unchanged. [Applied B1 diff](../outputs/verification/issue14-finalization/B1-applied.patch)

The final evidence check matched all **20 manifest digests and 60 listed files** to the recorded pins and replayed 169 parser results. Both v2 preflights passed the technical lock with the same 40 unique assignments, 40 `OK` responses, 38 numeric answers and two structured abstentions. An offline CLI check confirmed the official gate stopped both models before backend setup. [Frozen evidence and admission check](../outputs/verification/issue14-finalization/frozen-evidence-check.txt)

## Archived student execution procedure

The following block records the procedure used to produce the reviewed v2 full-roster artifacts. The full-roster CLI verifies the pinned probe digest, configuration, parser status, cell reference, runtime, overflow guard, cold repeat and 256-token output headroom. It records that technical provenance as `full_roster_gate`. D-05 authorization is a separate project decision.

### Non-interactive v2 full-roster preflight

For any separately authorized replay, start the [dedicated Ollama 0.40.22 server](ISSUE_14_PHASE_B.md#1-start-the-dedicated-server) with the reviewed settings and use a fresh client PowerShell. The block verifies the existing Qwen gate before running the two models sequentially at **24,576/1,024**. It keeps failures frozen and reports all 40 planned pairs, including missing responses and structured abstentions, with token and sampled peak VRAM statistics.

```powershell
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath 'C:\HCMUS\NLP\Final\lm02-issue14-upstream'
$Py = (Resolve-Path -LiteralPath '..\lm02-vietnamese-fin-verification\outputs\issue14-py3119\Scripts\python.exe').Path
$PyVersion = & $Py -B -c 'import platform; print(platform.python_version())'
if ($LASTEXITCODE -ne 0 -or $PyVersion -ne '3.11.9') { throw 'Python 3.11.9 is required' }
$env:OLLAMA_MAX_LOADED_MODELS = '1'
$env:OLLAMA_NUM_PARALLEL = '1'
$env:OLLAMA_CONTEXT_LENGTH = '8192'
$Qwen = 'qwen3.5:9b'
$Gemma = 'gemma4:e4b-it-q4_K_M'
$Stamp = Get-Date -Format 'yyyyMMdd-HHmmss-fffffff'
$Logs = New-Item -ItemType Directory -Force -Path "outputs\preflight\$Stamp-v2-roster"
$Logs = $Logs.FullName

function Invoke-PfJson {
    param([string[]]$Command, [int[]]$Allow = @(0))
    $Text = & $Py -B -X utf8 -m src.generation.run_generation @Command
    if ($LASTEXITCODE -notin $Allow) { throw "Issue #14 CLI exited $LASTEXITCODE" }
    ($Text -join "`n") | ConvertFrom-Json
}

function Save-PfJson {
    param($Value, [string]$Name)
    ConvertTo-Json -InputObject $Value -Depth 30 |
        Set-Content -LiteralPath (Join-Path $Logs $Name) -Encoding utf8
}

$Inputs = Invoke-PfJson -Command @('validate-inputs', '--prompt-version', 'gen_pilot_v2')
if ($Inputs.assigned_inputs.Count -ne 20 -or
    $Inputs.dataset.source_sha256 -ne 'sha256:e70b6bafc8a9fa8fd945b0b0a29e003eeb46c7f8c252605bfc8456eb112d7a4a' -or
    $Inputs.prompt_hash -ne 'sha256:40e7d9b1d64631ba7aad717b70eee21c6894a49d5322e4822ccefea09cc01cda' -or
    $Inputs.assignment_list_hash -ne 'sha256:001d4abb75ca8fa4c70c8cf5786dc8e89898805b17bdb2d5a0ac6772f25f0e89') { throw 'Unexpected pilot identity' }
Save-PfJson $Inputs 'pilot-inputs.json'
$Settings = @('--split','pilot','--prompt-version','gen_pilot_v2','--format-mode','prompt_json',
              '--num-ctx','24576','--max-tokens','1024')
$ProbeId = 'expr-20261215-004426-7830598-QA_P0016-prompt_json'
$ProbeHash = 'sha256:f70260137885b65ea2901728e6b4bcd153d83b1450049861011bf64561009a3d'
$Gate = Invoke-PfJson -Command @('verify','--namespace','preflight','--dataset-version',$Inputs.dataset_version,
    '--run-id',$ProbeId,'--expected-manifest-hash',$ProbeHash)
Save-PfJson $Gate "$ProbeId-verified.json"
$Check = $Gate.response_checks | Select-Object -First 1
$GatePassed = ($Gate.stats.responses -eq 1 -and -not $Gate.stop_reason -and $Check.question_id -eq 'QA_P0016' -and
    $Check.parse_status -eq 'OK' -and $Check.has_cell_reference -and -not $Check.truncation -and
    $Gate.preflight_checks.no_truncation -and $Gate.preflight_checks.deterministic_repeat -and
    1024 - $Check.runtime.eval_count -ge 256)
if (-not $GatePassed) { throw 'A passing Qwen targeted probe is required' }

function Measure-AnswerForms($Rows) {
    $Counts = [ordered]@{}
    foreach ($Form in @('numeric_answer','structured_abstention','other_null_answer','unparsed','no_response')) {
        $Counts[$Form] = @($Rows | Where-Object AnswerForm -eq $Form).Count
    }
    $Counts
}
$Smi = (Get-Command nvidia-smi.exe).Source
$Runs = @()
$AllRows = @()
foreach ($Model in @($Qwen,$Gemma)) {
    $Role = if ($Model -eq $Qwen) { 'qwen' } else { 'gemma' }
    $Id = "$Stamp-$Role-v2-roster"
    $GpuPath = Join-Path $Logs "$Id-gpu.csv"
    if (Test-Path -LiteralPath $GpuPath) { throw "Existing samples for $Id. Use a new authorized run ID." }
    $Sampler = Start-Process -FilePath $Smi -WindowStyle Hidden -PassThru -ArgumentList @(
        '--query-gpu=timestamp,uuid,memory.used,memory.total,utilization.gpu','--format=csv,noheader,nounits','-lms','250'
    ) -RedirectStandardOutput $GpuPath -RedirectStandardError (Join-Path $Logs "$Id-gpu.stderr.log")
    try {
        $Trial = Invoke-PfJson -Allow @(0,1) -Command (@('preflight','--model',$Model,'--run-id',$Id,'--context-scan',
            '--v2-roster',$ProbeId,$ProbeHash) + $Settings)
    } finally {
        $Sampler.Refresh()
        if (-not $Sampler.HasExited) {
            Stop-Process -InputObject $Sampler -ErrorAction SilentlyContinue
            if (-not $Sampler.WaitForExit(5000)) { Write-Warning "Check the GPU sampler for $Id" }
        }
    }
    Save-PfJson $Trial "$Id-result.json"
    $Checked = Invoke-PfJson -Command @('verify','--namespace','preflight','--dataset-version',$Inputs.dataset_version,
        '--run-id',$Id,'--expected-manifest-hash',$Trial.manifest_hash)
    Save-PfJson $Checked "$Id-verified.json"
    $Config = $Checked.identity.config
    if ($Checked.assignment_list_hash -ne $Inputs.assignment_list_hash -or $Checked.stats.assigned -ne 20 -or
        $Checked.identity.model_id -ne $Model -or $Checked.identity.prompt_hash -ne $Inputs.prompt_hash -or
        $Checked.identity.backend.version -ne '0.40.22' -or $Config.num_ctx -ne 24576 -or
        $Config.max_tokens -ne 1024 -or $Config.format_mode -ne 'prompt_json' -or
        $Config.temperature -ne 0 -or $Config.seed -ne 20261209 -or $Config.think -or $Config.truncate -or $Config.shift -or
        $Checked.full_roster_gate.qwen_probe_run_id -ne $ProbeId -or
        $Checked.full_roster_gate.qwen_probe_manifest_hash -ne $ProbeHash) {
        throw "Unexpected frozen roster or gate identity for $Id"
    }
    $ByQuestion = @{}
    foreach ($Response in $Checked.response_checks) { $ByQuestion[$Response.question_id] = $Response }
    $ModelRows = @(foreach ($Assignment in $Checked.assigned_inputs) {
        $Question = $Assignment.question_id
        $Response = $ByQuestion[$Question]
        [pscustomobject]@{
            Model = $Model
            Question = $Question
            Outcome = $Checked.outcomes.PSObject.Properties[$Question].Value
            AnswerForm = if ($Response) { $Response.answer_form } else { 'no_response' }
            HasCellReference = if ($Response) { $Response.has_cell_reference } else { $null }
            PromptTokens = $Response.prompt_tokens
            OutputTokens = $Response.runtime.eval_count
            EffectiveContext = $Response.runtime.context_length
        }
    })
    $AllRows += $ModelRows
    $Samples = @(Import-Csv -LiteralPath $GpuPath -Header Timestamp,Uuid,UsedMiB,TotalMiB,UtilPct |
        Where-Object { $_.UsedMiB -match '^\s*\d+\s*$' -and $_.TotalMiB -match '^\s*\d+\s*$' })
    $Peaks = @($Samples | Group-Object Uuid | ForEach-Object {
        $Peak = ($_.Group | ForEach-Object { [int]$_.UsedMiB } | Measure-Object -Maximum).Maximum
        [pscustomobject]@{ Uuid = $_.Name.Trim(); Samples = $_.Count; PeakMiB = $Peak;
            FreeAtPeakMiB = [int]$_.Group[0].TotalMiB - $Peak }
    })
    $Measured = @($ModelRows | Where-Object { $null -ne $_.PromptTokens })
    $OutputStats = $Measured | Measure-Object -Property OutputTokens -Minimum -Maximum -Average
    $Runs += [pscustomobject]@{
        Model = $Model; RunId = $Id; Digest = $Trial.manifest_hash; StopReason = $Checked.stop_reason
        ParseStatuses = $Checked.stats.by_parse_status; Attempts = $Checked.stats
        Checks = $Checked.preflight_checks; GpuPeaks = $Peaks
        RuntimePass = ($Checked.stats.responses -eq 20 -and -not $Checked.stop_reason -and
            $Checked.preflight_checks.no_truncation -and $Checked.preflight_checks.deterministic_repeat)
        OutputHeadroomPass = ($Measured.Count -eq 20 -and 1024 - $OutputStats.Maximum -ge 256)
        PromptTokens = $Measured | Measure-Object -Property PromptTokens -Minimum -Maximum -Average
        OutputTokens = $OutputStats
        AnswerForms = Measure-AnswerForms $ModelRows
    }
}

if ($AllRows.Count -ne 40 -or @($AllRows | Group-Object Model,Question).Count -ne 40) {
    throw 'Expected exactly 40 unique model/question assignments'
}
$AllRows | Export-Csv -LiteralPath (Join-Path $Logs 'full-roster-pairs.csv') -Encoding utf8 -NoTypeInformation
$Report = [pscustomobject]@{
    Assigned = $AllRows.Count
    StructurallyOK = @($AllRows | Where-Object Outcome -eq 'OK').Count
    Outcomes = @($AllRows | Group-Object Outcome | Select-Object Name,Count)
    AnswerForms = Measure-AnswerForms $AllRows
    Runs = $Runs
}
Save-PfJson $Report 'full-roster-summary.json'
$Report | Select-Object Assigned,StructurallyOK,Outcomes,AnswerForms
```

Use the digests, verified manifests, `attempts.jsonl` and `preflight_checks.jsonl` as authoritative evidence of outcomes, guard rejection and deterministic repeat. `full-roster-pairs.csv` and `full-roster-summary.json` are derived from verified runs. The GPU samples and their peak summaries are supplementary device-wide measurements. A missing sampler or sparse sampling leaves peak headroom unverified. Review per-model parse statuses, answer forms, context checks and VRAM headroom with D-05. Use new run IDs for any separately authorized retry and keep the old run directories. Unattempted slots and failed runs stay visible.
