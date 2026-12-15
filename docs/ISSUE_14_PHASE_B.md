# Issue #14 Phase B integration checkpoint

**The v2 full-roster preflight passed technical verification with 40/40 structurally valid responses.** The student confirmed the tested configuration and B2 admission patch, and Claude Code’s targeted re-review returned **ACCEPT WITH CONDITIONS**. The detailed D-06 terms and launch preparation are now approved. The reviewed enablement is applied in the working tree. Student execution still requires the committed revision, green CI and a trusted custodian registry. The three separate numeric defects still block official B2 scoring. [Controlled launch runbook](ISSUE_14_OFFICIAL_LAUNCH.md) · [Finalization approval](ISSUE_14_D05_DECISION_PROPOSAL.md#official-launch-finalization-approval)

## Synchronized worktree

| Item | Verified state |
| --- | --- |
| Original | `C:\HCMUS\NLP\Final\lm02-vietnamese-fin-verification` on `long/14-schema-candidate-pilot` at `7252241`. The original working files, Python environment and cache artifacts stayed in place. |
| Integration | `C:\HCMUS\NLP\Final\lm02-issue14-upstream` on `long/14-upstream-review` at `ac9d2bf`. The sparse allowlist was checked before checkout. It materialized source, policies, schemas, tests, audit metadata, `data/README.md` and the pinned visible export. The index is empty. |
| Backup and transfer | `C:\HCMUS\NLP\Final\issue14-sync-backup-20261214-193432-126466\SHA256.json`, digest `ae4ea2fb1f5654aaf1a0142fb3bf249b49c6c32c586b6847ecc610e2deb235e8`. All 22 backed-up files, including 2 tracked modifications and 20 untracked files, matched the source by SHA-256 after transfer and before implementation changes. |
| Visible input | The merged export is the only overlapping path. It is byte-identical to the backup and the original pinned export. The upstream tracked copy remains in use with the original file-specific `.gitattributes` rule. |

## Reviewed input and VND convention

The visible export was copied byte-for-byte from the temporary bare fetch of [PR #52](https://github.com/nnkhlh376/lm02-vietnamese-fin-verification/pull/52). The copy used only `git cat-file blob <revision>:data/inputs/qa_inputs.jsonl` and verified its SHA-256 before writing. The revision is `01398f3184e7b3d9f5285b876ee4ceedb1034d96`, the Git blob is `3dbc7e09bdd0d9b3c3b51d905acc4b5cbf06594a`, and the 604,551-byte export has SHA-256 `e70b6bafc8a9fa8fd945b0b0a29e003eeb46c7f8c252605bfc8456eb112d7a4a`. The exact bytes are at `data/inputs/qa_inputs.jsonl`. The file-specific Git attribute preserves that checksum on Windows.

Validation covers 20 distinct IDs from `QA_P0001` through `QA_P0020`, 10 companies, 10 income statements, 10 balance sheets, and 4,200 finite cells across annual periods 2023–2025. Each table has unique `(item_code, year)` keys. Counts by visible wording are 4 lookups, 4 differences, 4 growth questions and 8 shares or margins. The result of `validate-inputs` contains the complete 20-item roster with both input and rendered-message hashes. The two approved model tags give the 40 planned pairs. The dataset remains `pilot`, `SOURCE_A_ONLY`, with scope `UNKNOWN` and PDF spot checks `NOT_DONE`. U cases remain in the separate PR export. DEV and TEST ingress remain closed.

PR #52's `build_table()` copies the Source A numeric value through `float(r.value)` with no rescaling. The row's `unit` comes from `unit_audit.csv`'s `scale` column. The 140 distinct visible item codes and all 4,200 cells agree with that audit's VND convention. D2 §3 states that VND in đồng is inferred from asset magnitudes and lacks PDF confirmation. Formula Policy §5 specifies `1e3`, `1e6` and `1e9` for thousands, millions and billions. The pilot prompt therefore states the export's intended VND-in-đồng convention and instructs the model to write any requested conversion explicitly in the answer and expression. Canonical rendering preserves every numeric value and original unit. Model-written unit, scale, arithmetic and evidence errors are preserved for verification. [PR #52 data projection](https://github.com/nnkhlh376/lm02-vietnamese-fin-verification/blob/01398f3184e7b3d9f5285b876ee4ceedb1034d96/src/data/generate_gold_qa.py) · [D2 source decision](../data/audit/D2_source_decision.md) · [Unit audit](../data/audit/unit_audit.csv) · [Formula Policy](FORMULA_POLICY.md)

## Review findings resolved

| Finding | Evidence at the implementation checkpoint |
| --- | --- |
| B1. Pilot ingress | Fixed-path, SHA-pinned loader validates a closed schema and the approved ID/company/statement roster before rendering or contacting Ollama. It verifies the nested table ID, allowed period, units and cell uniqueness. CLI canaries at root, table and cell depth fail before rendering or generation. The byte pin also blocks changes to otherwise allowed free text. Fixture ingress remains separate. |
| B2. Completed-response preservation | An empty evidence ID now returns `SCHEMA_INVALID` with `SCHEMA_CONSTRAINT`. An end-to-end simulation retains the exact completion, its preceding transport failure and the successful response attempt, freezes them, and reaches the last assignment. Terminal transport/backend failures have attempt records without candidate rows. |
| M1. Preflight and reproducibility | Pilot preflight verifies the exact source, roster, rendered messages, model digests, prompt and schema hashes, inference settings and host metadata. Each prompt is freshly measured. Requests disable input truncation and context shifting. An intentionally over-context synthetic probe must receive an explicit context error. An official response must match its cold preflight prompt token count. The runner records GPU placement, detects measured context or output-budget violations, and repeats one structurally valid preflight completion on a fresh load to test determinism. The separate structured-output probe checks the full schema and expression grammar. The manifest contains source and assignment hashes, UTC start and freeze times, GPU/driver, model settings, versions, diagnostic hashes and assignment outcomes. Pilot readers require the trusted manifest digest. The installed backend's behavior and actual token counts require student execution. [Ollama 0.40.22 chat request fields](https://github.com/ollama/ollama/blob/v0.40.22/api/types.go#L126) |
| M2. Structural recovery | The parser handles allowed top-level JSON in surrounding prose and rejects the reviewed prose-plus-array case. It rejects recovery across competing JSON delimiters and keeps failed raw completions. It never evaluates or repairs model arithmetic. |
| Minor schema and data gaps | The runtime registers a timestamp validator without adding dependencies. Response attempts require empty error fields and failed attempts require an error class. B0/B1/B2/P1 examples and join tests cover the shared schema. Verifier joins must match candidate ID, question ID and cache key. Issue #4 shared client interfaces and legacy v0.1 admission remain covered. The VND convention and accepted operation mix are recorded above. |

### Targeted re-review fixes

| Finding | Resolution |
| --- | --- |
| Virtual environment | Phase A and B point to the separate Python 3.11.9 environment used for checkpoint reproduction. The existing `.venv` still carries the Python 3.12.10 metadata. |
| Tracked and untracked whitespace | Check tracked diffs and compare every untracked implementation file to `/dev/null` with Git's whitespace checker. Ruff checks repository Python files regardless of Git status. These checks operate on the worktree without staging. |
| Official-run selection | Reconciliation requires an independently pinned registry that covers every official run directory. It verifies frozen superseded runs and reports explicit approval references. An interrupted run must remain in the inventory and requires approval to be superseded. |
| Extreme numeric outputs | The parser rejects numeric answers, evidence years, expression constants and expression reference years outside the finite binary64 range before they reach parsed candidate fields. Version 1.0 readers also reject out-of-range numeric fields in stored records. Existing finite integers keep their exact stored values. The original completion and its attempt still freeze and the batch can continue. |
| Execution evidence | Frozen artifacts and verified manifest digests are authoritative. PowerShell logs aid student review and supply sampled device-wide VRAM measurements. |

### Upstream and backend compatibility fixes

| Finding | Resolution |
| --- | --- |
| Formula Policy and Question Spec v1.1 | Candidate documentation describes the common tree and vocabulary. The adapter sends the stored tree to B2. P1 and the evaluator retain responsibility for reference grounding, permitted constants, direction and operand rules. The parser keeps emitting model-written arithmetic and the rendered messages retain their pinned hashes. |
| Shared verifier output and Gold Policy | `verify_b2` wraps the calculation verdict with the frozen candidate's identifiers and validation through `read_verifier_output`. It keeps B2 calculation-only and refuses to serialize non-finite calculation details. The shared reason enum includes `NO_ANSWER` and `PROGRAM_NOT_GROUNDED`. Optional `flags` carries `SCOPE_UNVERIFIED` separately from reasons. `WRONG_ANSWER` remains evaluator-only. Labels join to verified candidates in the evaluator. |
| Candidate/0.1 and Phase A fixtures | The version-aware reader accepts archived candidates without manufacturing cache provenance, and direct B2 now uses it for both versions. The shared B2 envelope requires a verified candidate/1.0 cache identity. The approved admission patch resolves the 15 legacy-admission failures introduced relative to `ac9d2bf`. Adapter regressions use pilot-shaped synthetic contexts because the upstream cell loader rejects Phase A's per-row `scale` field. |
| Ollama version | The executable pin and student inventory check require `0.40.22`. Manifests record the exact server version, and a frozen `0.40.21` preflight fails the identity match on `0.40.22`. Student metadata verification confirmed both exact model digests and boolean `think=false` support. Historical observations of `0.40.21` are retained in [Phase A](ISSUE_14_PHASE_A.md). [Ollama 0.40.22 release](https://github.com/ollama/ollama/releases/tag/v0.40.22) |
| Context rejection and token counts | The oversized-prompt guard recognizes the tagged runner's explicit wording, and the unrelated HTTP 400 regression still fails closed. `truncate=false` and `shift=false` stay explicit. `prompt_eval_count` supplies the total and cached tokens remain separate telemetry. A positive cached count still disqualifies a cold measurement. [Tagged context handling](https://github.com/ollama/ollama/blob/v0.40.22/llm/llama_server.go#L289) · [Tagged token accounting](https://github.com/ollama/ollama/blob/v0.40.22/llm/llama_server.go#L1579) |

### Failed-output semantics

`OK` means structurally usable. Numeric correctness, evidence, direction and unit correctness remain downstream checks. `EMPTY`, `PARSE_ERROR`, `SCHEMA_INVALID` and output `TRUNCATED` retain raw text and attempts with empty parsed fields. Input truncation or a preflight mismatch stops the run and marks outstanding assignments unattempted. Terminal HTTP/backend and exhausted transport failures contribute an attempt outcome with no candidate row. Each issue-pilot run assigns one completion slot per question per model. Transport retries remain attached to the same slot. Downstream scoring treatment for failed outputs remains a D-07 decision. Existing Formula Policy reason codes remain in use. The pilot cache loader verifies the frozen bytes, while downstream consumers also check the run's evidence status and `stop_reason`.

JSON exponent overflow and non-finite values retain the existing `PARSE_ERROR` path. Oversized decoded integers in an answer or evidence produce `SCHEMA_INVALID` with `SCHEMA_CONSTRAINT`. An out-of-range expression operand or reference year produces `SCHEMA_INVALID` with `EXPR_NOT_ALLOWED`. The guard limits values that can reach consumers as parsed data. D-07 still owns precision and underflow policy, domain bounds, scale-conversion and arithmetic error handling, and the scoring treatment of these failures. Consumers that perform arithmetic must handle invalid operations and non-finite results even when individual operands are finite.

## Changed files

| Files | Purpose |
| --- | --- |
| `.gitattributes` | Preserve the pinned visible-input bytes on checkout. The upstream `data/inputs/qa_inputs.jsonl` is byte-identical and has no Git diff. |
| `schemas/pilot_qa_input_schema.json`, `src/generation/input_builder.py`, `src/generation/prompts/gen_pilot_v1.txt` | Closed pilot ingress, approved dataset provenance and Vietnamese VND prompt. |
| `schemas/candidate_schema_v0.1.json`, `schemas/fixture_qa_input_schema.json`, `schemas/generator_output_schema.json`, `src/generation/prompts/gen_v1.txt`, `tests/fixtures/qa_inputs_phase_a.jsonl`, `tests/test_candidate_schema.py` | Retained Phase A and legacy contracts, fixtures and schema tests. |
| `src/generation/parse_output.py`, `src/generation/contracts.py`, `schemas/candidate_schema.json`, `schemas/verifier_output_schema.json` | Parser failure handling, timestamp and attempt validation, shared verifier vocabulary and joins. |
| `src/generation/ollama_client.py`, `src/generation/cache.py`, `src/generation/run_generation.py` | Preflight, guarded inference, reproducible cache and reconciliation. |
| `tests/test_generation_phase_b.py` | Offline regressions, CLI canaries, schema examples and simulated pilot. |
| `docs/ISSUE_14_PHASE_A.md`, `docs/ISSUE_14_PHASE_B.md` | Handoff and student execution instructions. |
| `src/verifiers/b2_adapter.py`, `src/verifiers/calculation.py`, `tests/test_issue14_sync.py`, `tests/test_generation_phase_a.py`, `tests/test_generation_phase_b.py` | B2 contract integration and offline synchronization regressions. The approved change in `calculation.py` is limited to version-aware admission. The original calculation tests from `ac9d2bf` still apply. |

## Python and offline verification

**Local evidence.** Links under `../outputs/` refer to gitignored files on the verification workstation. Git and PR checkouts exclude them.

Run in the synchronized worktree using the existing Python **3.11.9** interpreter at `C:\HCMUS\NLP\Final\lm02-vietnamese-fin-verification\outputs\issue14-py3119\Scripts\python.exe`. CI selects the Python 3.11 series. The commands below preserve the historical checkpoints. The full finalization run passed all 552 tests, including both candidate versions and historical cache and reconciliation coverage. [Per-test verification log](../outputs/verification/issue14-finalization/full-offline-pytest.txt)

```powershell
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath 'C:\HCMUS\NLP\Final\lm02-issue14-upstream'
$Py = (Resolve-Path -LiteralPath '..\lm02-vietnamese-fin-verification\outputs\issue14-py3119\Scripts\python.exe').Path
$env:PYTHONDONTWRITEBYTECODE = '1'
$PyVersion = (& $Py -B -c "import platform; print(platform.python_version())")
if ($LASTEXITCODE -ne 0 -or $PyVersion -ne '3.11.9') { throw 'Python 3.11.9 is required' }
& $Py -VV
New-Item -ItemType Directory -Force -Path .\outputs | Out-Null
$PytestTmp = Join-Path (Get-Location).Path ('outputs\pytest-' + [guid]::NewGuid().ToString('N'))
& $Py -B -X utf8 -m pytest -p no:cacheprovider -q --tb=short --basetemp $PytestTmp
$SuiteExit = $LASTEXITCODE
& $Py -B -m ruff check --no-cache .
if ($LASTEXITCODE -ne 0) { throw 'Ruff failed' }
git diff --check
if ($LASTEXITCODE -ne 0) { throw 'Tracked whitespace check failed' }
foreach ($Untracked in @(git ls-files --others --exclude-standard)) {
    $Issues = @(git -c core.autocrlf=false -c core.whitespace=cr-at-eol diff --no-index --check -- /dev/null $Untracked)
    if ($LASTEXITCODE -gt 1 -or $Issues.Count) {
        $Issues
        throw "Untracked whitespace check failed for $Untracked"
    }
}
if ($SuiteExit -ne 0) { Write-Warning "Complete pytest suite exited $SuiteExit. Compare failures with the B2 list below." }
```

| Check | Result |
| --- | --- |
| Complete pytest suite | **513 passed, 15 failed in 19.24 seconds** on Python 3.11.9 with pytest 9.2.0. The full suite ran, including the upstream synthetic tests. Zero exclusions. The same 15 legacy B2 cases failed immediately after transfer, before the targeted fixes. See `outputs/verification/full-pytest.log`. |
| Previous checkpoint coverage | **354 passed**, including the earlier 353-case suite and the old-backend manifest regression. See `outputs/verification/phase-checkpoint.log`. |
| Targeted compatibility and integrity | **132 passed** across the compatibility, Phase B, verifier-isolation, label-schema and Question Spec suites. Covers context errors, cold/cached counts, stale preflights, numeric retention, schema probes, pilot ingress, B2 adapter isolation, cache byte integrity and registry supersession. See `outputs/verification/targeted-final.log`. |
| Tracked and untracked checks | Ruff 0.17.6 lint passed. Git whitespace passed on tracked changes and all 21 untracked files. Both Git indexes are empty. |
| Fixture mock smoke | Four assigned and four retained, with one each of `OK`, `EMPTY`, `PARSE_ERROR` and `SCHEMA_INVALID`. Verified run `sync-20261214-194050-837-fixture`, digest `sha256:6bd613e1b4979707165257d68b151f61cb9461f8fd3eec4782856563ccda08f9`. |
| Pilot-roster mock smoke | 20 assigned and 20 retained, all `EMPTY` under the fixture mock rules, with zero unattempted. Verified run `sync-20261214-194050-837-pilot`, digest `sha256:e5048eb7bd3431029aebd021da937dc82a2dc45578c9d7548c98f93d00ccbcb2`. |
| PowerShell | Seven Phase B and five Phase A blocks parsed successfully. The offline command-flow check passed with the real rendered roster and simulated Ollama and GPU data. It exercised the matrix, output-reserve retry, per-question and peak reports, schema probes and smallest-context selection. See `outputs/verification/powershell-20261214-194146-659`. |
| Official input validation | 20 roster entries. The SHA-256 over the assignment list with exact rendered-message hashes is `sha256:81b4f40466c2caf06174d4400569a5129c4a821aae8c4341aaea73b2de1dba48`. |

The 15 upstream failures are all in `tests/test_calculation.py`. The existing B2 reader tries to validate each legacy candidate against the v1 schema and stops at the missing `prompt_hash` field. This affects `test_b2_policy_section_8` (six cases), `test_b2_cap_growth` (three cases), `test_b2_missing_evidence_is_calc_error`, `test_b2_program_without_numeric_answer_is_rejected`, `test_b2_difference_in_billion_and_decrease`, `test_b2_percent_answer_for_money_program_is_mismatch`, `test_context_with_gold_field_is_rejected` and `test_cli_runs_b2_over_a_cache`. The last two fail before reaching their context check or CLI output assertion. The upstream tests retain their original expectations.

## Student-run targeted prompt refinement

This section records the initial v2 probes. Their verified results and the next commands are in the [interim preflight report](ISSUE_14_PREFLIGHT_REPORT.md).

Both full-roster Prompt-JSON scans at 24,576 and 32,768 produced 29/40 structurally usable candidates. The same 11 pairs used invalid reference delimiters. `gen_pilot_v2` adds the literal delimiter rule, valid and invalid reference examples, a prohibition on prose, tool-call markers and terminal punctuation inside the expression, and a complete JSON example with a non-null expression built from synthetic item codes. All other prompt text is identical to `gen_pilot_v1`. Use `git diff --no-index -- src/generation/prompts/gen_pilot_v1.txt src/generation/prompts/gen_pilot_v2.txt` to see the exact additions. Git returns 1 when the files differ.

| Identity | SHA-256 |
| --- | --- |
| Approved visible export | `sha256:e70b6bafc8a9fa8fd945b0b0a29e003eeb46c7f8c252605bfc8456eb112d7a4a` |
| `gen_pilot_v1` system prompt | `sha256:f33a900fcd4df5a2f39f6b7b2026d258a39679d9d9e5408cc3ce24ae6efc6698` |
| `gen_pilot_v2` system prompt | `sha256:40e7d9b1d64631ba7aad717b70eee21c6894a49d5322e4822ccefea09cc01cda` |
| `gen_pilot_v2` full roster with recomputed message hashes | `sha256:001d4abb75ca8fa4c70c8cf5786dc8e89898805b17bdb2d5a0ac6772f25f0e89` |

`--prompt-version gen_pilot_v2` is available for offline pilot rendering and validation and for single-question pilot preflight. The gated full-roster path is documented in the preflight report. The version and canonical LF UTF-8 digest join the existing run identity. Candidate and assignment hashes are recomputed from that identity and the rendered messages. Historical manifests still verify with their original digests. [Prompt registry](../src/generation/input_builder.py) · [Targeted regressions](../tests/test_generation_phase_b.py)

The refinement changes `src/generation/prompts/gen_pilot_v2.txt`, `src/generation/input_builder.py`, `src/generation/run_generation.py`, `tests/test_generation_phase_b.py` and this runbook. Offline verification on Python 3.11.9 passed 59 targeted tests, Ruff lint, Git whitespace checks and both mock smoke runs. The complete 532-case suite recorded 517 passed and the same 15 branch-introduced B2 legacy-admission failures listed above. Both prompt versions render the same 20 question IDs, input hashes and user messages. All 20 rendered-message hashes changed with the new system prompt. The audit reverified 12 v1 manifests and all 36 files they list and replayed 124 candidate records and six cold-repeat records. All nine PowerShell blocks parsed. The mocked targeted flow verified that Qwen runs only after both Gemma probes pass, that the schema probe has a separate command, and that null and constant-only expressions fail the syntax gate. See `outputs/verification/prompt-v2-targeted.log` and `outputs/verification/prompt-v2-full.log`.

For the targeted probes, use the dedicated [Ollama server setup below](#1-start-the-dedicated-server) with the same environment as the prior run. Use 24,576 context and a 1,024-token output reserve for every probe. This block starts in the synchronized worktree, records each published manifest digest, reopens the frozen run and checks its identity before inspecting the candidate.

```powershell
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath 'C:\HCMUS\NLP\Final\lm02-issue14-upstream'
$Py = (Resolve-Path -LiteralPath '..\lm02-vietnamese-fin-verification\outputs\issue14-py3119\Scripts\python.exe').Path
$PyVersion = & $Py -B -c 'import platform; print(platform.python_version())'
if ($LASTEXITCODE -ne 0 -or $PyVersion -ne '3.11.9') { throw 'Python 3.11.9 is required' }
$env:OLLAMA_MAX_LOADED_MODELS = '1'
$env:OLLAMA_NUM_PARALLEL = '1'
$env:OLLAMA_CONTEXT_LENGTH = '8192'
$Stamp = Get-Date -Format 'yyyyMMdd-HHmmss-fffffff'
$Logs = Join-Path (Get-Location).Path "outputs\preflight\$Stamp-gen_pilot_v2"
New-Item -ItemType Directory -Path $Logs | Out-Null
$Prompt = 'gen_pilot_v2'
$PromptHash = 'sha256:40e7d9b1d64631ba7aad717b70eee21c6894a49d5322e4822ccefea09cc01cda'
$RosterHash = 'sha256:001d4abb75ca8fa4c70c8cf5786dc8e89898805b17bdb2d5a0ac6772f25f0e89'

function Invoke-RefinementJson {
    param([string[]]$LmCommand, [int[]]$Allow = @(0))
    $Text = & $Py -B -X utf8 -m src.generation.run_generation @LmCommand
    if ($LASTEXITCODE -notin $Allow) { throw "Issue #14 CLI exited $LASTEXITCODE" }
    ($Text -join "`n") | ConvertFrom-Json
}

function Test-CellReference($Node) {
    if ($null -eq $Node) { return $false }
    if ($Node.PSObject.Properties['ref']) { return $true }
    foreach ($Child in $Node.args) {
        if (Test-CellReference $Child) { return $true }
    }
    return $false
}

$Prior = Get-Content -Raw -Encoding utf8 -LiteralPath 'outputs\preflight\20261214-202329-876\pilot-inputs.json' | ConvertFrom-Json
$Inputs = Invoke-RefinementJson -LmCommand @('validate-inputs', '--prompt-version', $Prompt)
$PriorRows = @($Prior.assigned_inputs | ForEach-Object { "$($_.question_id) $($_.input_hash)" })
$NewRows = @($Inputs.assigned_inputs | ForEach-Object { "$($_.question_id) $($_.input_hash)" })
if ($Inputs.prompt_version -ne $Prompt -or $Inputs.prompt_hash -ne $PromptHash -or
    $Inputs.assignment_list_hash -ne $RosterHash -or $NewRows.Count -ne 20 -or
    $Inputs.dataset.source_sha256 -ne $Prior.dataset.source_sha256 -or
    (Compare-Object $PriorRows $NewRows)) { throw 'Unexpected prompt or visible-input identity' }
$Inputs | ConvertTo-Json -Depth 25 | Set-Content -LiteralPath (Join-Path $Logs 'pilot-inputs.json') -Encoding utf8

function Invoke-RefinementProbe {
    param([string]$Model, [string]$Question, [string]$Mode = 'prompt_json')
    $Id = "expr-$Stamp-$Question-$Mode"
    $Trial = Invoke-RefinementJson -Allow @(0, 1) -LmCommand @(
        'preflight', '--split', 'pilot', '--model', $Model, '--run-id', $Id,
        '--question-id', $Question, '--prompt-version', $Prompt, '--format-mode', $Mode,
        '--num-ctx', '24576', '--max-tokens', '1024'
    )
    $Trial | ConvertTo-Json -Depth 25 | Set-Content -LiteralPath (Join-Path $Logs "$Id-result.json") -Encoding utf8
    $Verified = Invoke-RefinementJson -LmCommand @(
        'verify', '--namespace', 'preflight', '--dataset-version', $Inputs.dataset_version,
        '--run-id', $Id, '--expected-manifest-hash', $Trial.manifest_hash
    )
    $Expected = $Inputs.assigned_inputs | Where-Object question_id -eq $Question
    $Assigned = $Verified.assigned_inputs[0]
    $Config = $Verified.identity.config
    if ($Verified.identity.backend.version -ne '0.40.22' -or $Verified.identity.model_id -ne $Model -or
        $Verified.identity.prompt_version -ne $Prompt -or $Verified.identity.prompt_hash -ne $PromptHash -or
        $Config.num_ctx -ne 24576 -or $Config.max_tokens -ne 1024 -or $Config.format_mode -ne $Mode -or
        $Verified.assigned_inputs.Count -ne 1 -or $Assigned.question_id -ne $Question -or
        $Assigned.input_hash -ne $Expected.input_hash -or $Assigned.messages_hash -ne $Expected.messages_hash) {
        throw "Frozen probe identity differs for $Id"
    }
    $Verified | ConvertTo-Json -Depth 25 | Set-Content -LiteralPath (Join-Path $Logs "$Id-verified.json") -Encoding utf8
    $File = Join-Path (Split-Path -Parent $Trial.manifest) 'candidates.jsonl'
    $Candidate = Get-Content -Encoding utf8 -LiteralPath $File | ConvertFrom-Json
    $Response = $Verified.response_checks | Select-Object -First 1
    $HasReference = Test-CellReference $Candidate.program
    $Summary = [pscustomobject]@{
        Question = $Question
        Model = $Model
        Mode = $Mode
        Manifest = $Trial.manifest
        Digest = $Trial.manifest_hash
        StopReason = $Verified.stop_reason
        ParseStatus = $Response.parse_status
        ParseError = $Candidate.parse_error.code
        Expression = $Candidate.program_expr
        HasReference = $HasReference
        PromptTokens = $Response.prompt_tokens
        CompletionTokens = $Response.runtime.eval_count
        Passed = ($Verified.stats.responses -eq 1 -and -not $Verified.stop_reason -and
            $Response.parse_status -eq 'OK' -and -not $Response.truncation -and $HasReference -and
            $Verified.preflight_checks.no_truncation -and $Verified.preflight_checks.deterministic_repeat -and
            1024 - $Response.runtime.eval_count -ge 256)
    }
    $Summary | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath (Join-Path $Logs "$Id-summary.json") -Encoding utf8
    $Summary
}

$Gemma = 'gemma4:e4b-it-q4_K_M'
$Qwen = 'qwen3.5:9b'
$First = Invoke-RefinementProbe -Model $Gemma -Question 'QA_P0010'
$First | Format-List
$Second = Invoke-RefinementProbe -Model $Gemma -Question 'QA_P0008'
$Second | Format-List
if ($First.Passed -and $Second.Passed) {
    Invoke-RefinementProbe -Model $Qwen -Question 'QA_P0015' | Format-List
}
```

Run the following optional command in the same PowerShell only after D-05 authorizes the structured schema probe.

```powershell
Invoke-RefinementProbe -Model $Gemma -Question 'QA_P0010' -Mode 'schema' | Format-List
```

A passing probe has an `OK` parse and at least one canonical reference in its parsed tree, an explicit overflow rejection, no input or output truncation, and a fresh repeat with identical raw response bytes and prompt-token counts. The runner requires the requested effective context, full GPU placement, a cold prompt and a normal output stop. The wrapper also requires the existing 256-token output headroom. Null and constant-only trees can be structurally valid and fail this syntax experiment. The test leaves answers, evidence, operands, periods, units, scale and financial correctness for downstream evaluation. The verified `MANIFEST.json` and hashed cache files are authoritative. PowerShell results and summaries are supplementary.

D-05 governs authorization for additional experiments such as the optional schema probe. The current approval covers the tested Prompt-JSON configuration. D-06 governs the official counting and shortfall rules. Targeted probes supply diagnostic evidence outside the official denominator. The genuine pilot is outside this checkpoint. [Decision record](ISSUE_14_D05_DECISION_PROPOSAL.md)

## Archived live preflight procedure (prior authorization undocumented)

This four-context procedure documents the earlier matrix. The record does not establish contemporaneous D-05 authorization for the historical trials. The report records the measured token counts and preserves the v2 full-roster block. Use the controlled launch runbook for official generation.

Use the two reviewed model digests, Ollama `0.40.22`, `Q4_K_M`, `think=false`, temperature 0, seed 20261209 and one resident model. The original 8192 context is the diagnostic baseline. Try 16384, 24576 and 32768 under the same settings where feasible. Start with `num_predict=1024` so the initial trials are comparable. These are experimental settings. The 15–19K estimate for some balance sheets remains unverified. The balance-sheet user messages occupy 46,682–47,640 UTF-8 bytes before the system message and model template. Use the cold `/api/chat` counts to test the estimate and measure VRAM on the student's RTX 5070 Ti Laptop GPU (reported capacity 12,227 MiB). Use new preflight runs and verify their digests under the pinned backend. [Ollama chat telemetry](https://docs.ollama.com/api/chat)

### 1. Start the dedicated server

In a dedicated PowerShell, exit any tray server occupying port 11434 before starting this instance. Keep optional flash-attention and KV-cache settings consistent across trials and record any approved changes. The server default below is 8192. Each trial sends `num_ctx` explicitly and checks the effective `/api/ps` context. [Ollama running-model telemetry](https://docs.ollama.com/api/ps)

```powershell
$env:OLLAMA_HOST = '127.0.0.1:11434'
$env:OLLAMA_MAX_LOADED_MODELS = '1'
$env:OLLAMA_NUM_PARALLEL = '1'
$env:OLLAMA_CONTEXT_LENGTH = '8192'
ollama serve
```

### 2. Verify the reviewed inputs and installed model metadata

Use a second PowerShell for all remaining blocks. The setup enters the synchronized worktree and locates the existing Python environment. Each preflight call gets a unique run ID.

```powershell
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath 'C:\HCMUS\NLP\Final\lm02-issue14-upstream'
$Py = (Resolve-Path -LiteralPath '..\lm02-vietnamese-fin-verification\outputs\issue14-py3119\Scripts\python.exe').Path
$env:PYTHONDONTWRITEBYTECODE = '1'
$PyVersion = (& $Py -B -c "import platform; print(platform.python_version())")
if ($LASTEXITCODE -ne 0 -or $PyVersion -ne '3.11.9') { throw 'Python 3.11.9 is required' }
$Stamp = Get-Date -Format 'yyyyMMdd-HHmmss-fff'
$Logs = Join-Path (Get-Location).Path "outputs\preflight\$Stamp"
New-Item -ItemType Directory -Force -Path $Logs | Out-Null
$Version = 'pilot_pr52_01398f3184e7'
$ExpectedOllamaVersion = '0.40.22'
$Models = [ordered]@{
    qwen = 'qwen3.5:9b'
    gemma = 'gemma4:e4b-it-q4_K_M'
}
$ExpectedModelDigests = @{
    'qwen3.5:9b' = 'sha256:56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90'
    'gemma4:e4b-it-q4_K_M' = 'sha256:dc35e8d9c6061baa6f0fa870975ab6932e2542b579b13ea0f199fa4bb7300c9c'
}
$env:OLLAMA_MAX_LOADED_MODELS = '1'
$env:OLLAMA_NUM_PARALLEL = '1'
$env:OLLAMA_CONTEXT_LENGTH = '8192'
$Smi = (Get-Command nvidia-smi.exe).Source

function Invoke-Lm02Json {
    param([string[]]$LmCommand, [int[]]$Allow = @(0))
    $Output = & $Py -B -X utf8 -m src.generation.run_generation @LmCommand
    $Code = $LASTEXITCODE
    if ($Code -notin $Allow) { throw "LM02 command exited $Code" }
    return (($Output -join "`n") | ConvertFrom-Json)
}

function Save-Lm02Json {
    param($Payload, [string]$Path)
    ConvertTo-Json -InputObject $Payload -Depth 25 |
        Set-Content -LiteralPath $Path -Encoding utf8
}

$Inputs = Invoke-Lm02Json -LmCommand @('validate-inputs')
if ($Inputs.assigned_inputs.Count -ne 20 -or $Inputs.dataset_version -ne $Version -or
    $Inputs.assignment_list_hash -ne 'sha256:81b4f40466c2caf06174d4400569a5129c4a821aae8c4341aaea73b2de1dba48') {
    throw 'Unexpected pilot roster, version or rendered-message hashes'
}
Save-Lm02Json $Inputs (Join-Path $Logs 'pilot-inputs.json')
$StatementByQuestion = @{}
foreach ($Rendered in @(Invoke-Lm02Json -LmCommand @('render', '--split', 'pilot'))) {
    $Visible = ConvertFrom-Json -InputObject $Rendered.messages[1].content
    $StatementByQuestion[$Rendered.question_id] = $Visible.visible_context.statement
}

$Inventory = @(Invoke-Lm02Json -LmCommand @('inventory'))
if ($Inventory.Count -ne $Models.Count) { throw 'Unexpected number of approved models' }
foreach ($Model in $Inventory) {
    if ($Model.digest -ne $ExpectedModelDigests[$Model.tag] -or $Model.quantization -ne 'Q4_K_M' -or
        $Model.backend.version -ne $ExpectedOllamaVersion -or $false -notin @($Model.thinking.values)) {
        throw "Unexpected Ollama metadata for $($Model.tag)"
    }
}
Save-Lm02Json $Inventory (Join-Path $Logs 'inventory.json')
& $Smi --query-gpu=uuid,name,driver_version,memory.total,memory.used --format=csv |
    Set-Content -LiteralPath (Join-Path $Logs 'gpu-baseline.csv') -Encoding utf8
if ($LASTEXITCODE -ne 0) { throw 'Could not query NVIDIA GPU metadata' }
Get-CimInstance Win32_ComputerSystem | Select-Object TotalPhysicalMemory |
    Export-Csv -LiteralPath (Join-Path $Logs 'system-memory.csv') -NoTypeInformation
```

### 3. Define the experiment and run the context matrix

The runner unloads the model before each measurement and disables prompt truncation and context shifting. The synthetic overflow probe must receive an explicit context rejection. A context scan continues through prompt-budget, explicit context, and output-length failures to collect as many exact counts as possible. OOM, failed guard, GPU placement and effective-context failures can stop the run early. Allow time for repeated cold loads. The sampling process records device-wide VRAM every 250 ms for each trial. Close unrelated GPU workloads and treat the sampled peak as a lower bound on the instantaneous maximum. [Ollama chat request fields](https://github.com/ollama/ollama/blob/main/api/types.go) · [NVIDIA sampling options](https://docs.nvidia.com/deploy/nvidia-smi/)

```powershell
$OutputReserve = 1024
$MinOutputHeadroom = 256
$Contexts = @(8192, 16384, 24576, 32768)

function Invoke-Lm02Trial {
    param([string]$Role, [int]$Context, [int]$OutputTokens, [string]$QuestionId)
    $Kind = if ($QuestionId) { 'schema' } else { 'scan' }
    $TrialStamp = Get-Date -Format 'yyyyMMdd-HHmmss-fffffff'
    $Id = "$TrialStamp-$Role-$Context-$OutputTokens-$Kind"
    $LmCommand = @(
        'preflight', '--split', 'pilot', '--model', $Models[$Role], '--run-id', $Id,
        '--num-ctx', "$Context", '--max-tokens', "$OutputTokens"
    )
    if ($QuestionId) {
        $LmCommand += @('--format-mode', 'schema', '--question-id', $QuestionId)
    } else {
        $LmCommand += '--context-scan'
    }

    $GpuPath = Join-Path $Logs "$Id-gpu.csv"
    $Sampler = Start-Process -FilePath $Smi -WindowStyle Hidden -PassThru -ArgumentList @(
        '--query-gpu=timestamp,uuid,memory.used,memory.total,utilization.gpu',
        '--format=csv,noheader,nounits', '-lms', '250'
    ) -RedirectStandardOutput $GpuPath -RedirectStandardError (Join-Path $Logs "$Id-gpu.stderr.log")
    try {
        $Result = Invoke-Lm02Json -LmCommand $LmCommand -Allow @(0, 1)
    } finally {
        $Sampler.Refresh()
        if (-not $Sampler.HasExited) {
            Stop-Process -InputObject $Sampler -ErrorAction SilentlyContinue
            if (-not $Sampler.WaitForExit(5000)) { Write-Warning "Check the GPU sampler for $Id" }
        }
    }

    Save-Lm02Json $Result (Join-Path $Logs "$Id-result.json")
    $Verified = Invoke-Lm02Json -LmCommand @(
        'verify', '--namespace', 'preflight', '--dataset-version', $Version, '--run-id', $Id,
        '--expected-manifest-hash', $Result.manifest_hash
    )
    Save-Lm02Json $Verified (Join-Path $Logs "$Id-verified.json")
    $Checks = @($Verified.response_checks | Where-Object { $_.prompt_tokens -gt 0 })
    $MeasuredByQuestion = @{}
    foreach ($Check in $Verified.response_checks) { $MeasuredByQuestion[$Check.question_id] = $Check }
    $TokenRows = @($Verified.assigned_inputs | ForEach-Object {
        $Qid = $_.question_id
        $Measured = $MeasuredByQuestion[$Qid]
        [pscustomobject]@{
            QuestionId = $Qid
            Statement = $StatementByQuestion[$Qid]
            PromptTokens = $Measured.prompt_tokens
            OutputTokens = $Measured.runtime.eval_count
            EffectiveContext = $Measured.runtime.context_length
            Outcome = $Verified.outcomes.PSObject.Properties[$Qid].Value
        }
    })
    $TokenRows | Export-Csv -LiteralPath (Join-Path $Logs "$Id-tokens.csv") -NoTypeInformation -Encoding utf8
    $BalanceSheet = $TokenRows | Where-Object { $_.Statement -eq 'balance_sheet' -and $_.PromptTokens -gt 0 } |
        Measure-Object -Property PromptTokens -Minimum -Maximum
    $Longest = $Checks | Sort-Object -Property @{Expression = 'prompt_tokens'; Descending = $true}, question_id |
        Select-Object -First 1
    $MaxOutput = ($Checks | ForEach-Object { $_.runtime.eval_count } | Measure-Object -Maximum).Maximum
    $ExpectedCount = if ($QuestionId) { 1 } else { 20 }

    $Samples = @(Import-Csv -LiteralPath $GpuPath -Header Timestamp,GpuUuid,UsedMiB,TotalMiB,GpuUtilPct |
        Where-Object { $_.UsedMiB -match '^\s*\d+\s*$' -and $_.TotalMiB -match '^\s*\d+\s*$' })
    $Peaks = @($Samples | Group-Object GpuUuid | ForEach-Object {
        $Peak = ($_.Group | ForEach-Object { [int]$_.UsedMiB } | Measure-Object -Maximum).Maximum
        $Total = [int]$_.Group[0].TotalMiB
        [pscustomobject]@{ GpuUuid = $_.Name.Trim(); Samples = $_.Count; PeakMiB = $Peak; FreeAtPeakMiB = $Total - $Peak }
    })
    Save-Lm02Json $Peaks (Join-Path $Logs "$Id-gpu-peaks.json")

    $RuntimePass = [bool](
        -not $Verified.stop_reason -and $Checks.Count -eq $ExpectedCount -and
        $Verified.preflight_checks.no_truncation -and $Verified.preflight_checks.deterministic_repeat -and
        $Longest.prompt_tokens + $OutputTokens -lt $Context
    )
    [pscustomobject]@{
        Role = $Role
        Context = $Context
        OutputReserve = $OutputTokens
        RunId = $Id
        Digest = $Result.manifest_hash
        Assigned = $Verified.stats.assigned
        Measured = $Checks.Count
        ParseOK = $Verified.stats.by_parse_status.OK
        StopReason = $Verified.stop_reason
        MaxPrompt = $Longest.prompt_tokens
        LongestQuestion = $Longest.question_id
        BalanceSheetMeasured = $BalanceSheet.Count
        BalanceSheetMinPrompt = $BalanceSheet.Minimum
        BalanceSheetMaxPrompt = $BalanceSheet.Maximum
        MaxOutput = $MaxOutput
        RuntimePass = $RuntimePass
        OutputHeadroomPass = $RuntimePass -and ($OutputTokens - $MaxOutput -ge $MinOutputHeadroom)
        GpuSamples = $Samples.Count
    }
}

$Trials = @()
$OomContext = @{}
foreach ($Context in $Contexts) {
    foreach ($Role in $Models.Keys) {
        if ($OomContext.ContainsKey($Role)) {
            Write-Warning "Skipping $Role at $Context after OOM at $($OomContext[$Role])"
            continue
        }
        try {
            $Trial = Invoke-Lm02Trial -Role $Role -Context $Context -OutputTokens $OutputReserve
            $Trials += $Trial
            if ($Trial.StopReason -eq 'out_of_memory') { $OomContext[$Role] = $Context }
        } catch {
            Write-Warning "$Role at $Context did not produce a verified result. $($_.Exception.Message)"
        }
    }
}
Save-Lm02Json $Trials (Join-Path $Logs 'context-trials.json')
$Trials | Format-Table Role,Context,Measured,MaxPrompt,MaxOutput,ParseOK,StopReason,RuntimePass,OutputHeadroomPass
```

If a trial only lacks output headroom, rerun both models at the relevant context with `2048` output tokens. The larger reserve still counts against the input budget. This block identifies such trials from a length stop or a passing scan close to the cap. If an earlier input-budget failure masked a length stop, review the per-question evidence before deciding whether more output space is feasible.

```powershell
$RetryContexts = @($Trials | Where-Object {
    $_.StopReason -eq 'output_truncated' -or ($_.RuntimePass -and -not $_.OutputHeadroomPass)
} | Select-Object -ExpandProperty Context -Unique)
foreach ($Context in $RetryContexts) {
    foreach ($Role in $Models.Keys) {
        if ($OomContext.ContainsKey($Role) -and $Context -ge $OomContext[$Role]) { continue }
        try {
            $Trial = Invoke-Lm02Trial -Role $Role -Context $Context -OutputTokens 2048
            $Trials += $Trial
            if ($Trial.StopReason -eq 'out_of_memory') { $OomContext[$Role] = $Context }
        } catch {
            Write-Warning "$Role at $Context with 2048 output tokens lacked a verified result. $($_.Exception.Message)"
        }
    }
}
Save-Lm02Json $Trials (Join-Path $Logs 'context-trials.json')
```

### 4. Probe schema mode on the longest measured prompt and review

The block tries shared configurations in increasing context and output-reserve order. It checks that each generator has a passing trial at the same settings, then runs the separate schema probe on each generator's own longest measured question. If the structured probe fails, keep the frozen failure for D-05 and review its cause before deciding the batch format. The first passing configuration is a proposal for review, subject to the criteria below.

```powershell
$Eligible = @($Trials | Where-Object { $_.OutputHeadroomPass -and $_.GpuSamples -gt 0 } |
    Group-Object Context,OutputReserve |
    Where-Object { @($_.Group.Role | Sort-Object -Unique).Count -eq $Models.Count } |
    Sort-Object -Property @{Expression = { $_.Group[0].Context }}, @{Expression = { $_.Group[0].OutputReserve }})
$Proposal = $null
foreach ($TrialGroup in $Eligible) {
    $SchemaTrials = @()
    foreach ($Role in $Models.Keys) {
        $Plain = $TrialGroup.Group | Where-Object Role -eq $Role | Select-Object -First 1
        try {
            $SchemaTrials += Invoke-Lm02Trial -Role $Role -Context $Plain.Context `
                -OutputTokens $Plain.OutputReserve -QuestionId $Plain.LongestQuestion
        } catch {
            Write-Warning "No verified schema probe for $Role at $($Plain.Context). $($_.Exception.Message)"
        }
    }
    $SchemaTrialId = $TrialGroup.Group[0].RunId
    Save-Lm02Json $SchemaTrials (Join-Path $Logs "$SchemaTrialId-schema-trials.json")
    if (@($SchemaTrials | Where-Object {
        $_.OutputHeadroomPass -and $_.ParseOK -eq 1 -and $_.GpuSamples -gt 0
    }).Count -eq $Models.Count) {
        $Proposal = [pscustomobject]@{
            Context = $TrialGroup.Group[0].Context
            OutputReserve = $TrialGroup.Group[0].OutputReserve
            PromptJson = @($TrialGroup.Group)
            SchemaProbes = $SchemaTrials
        }
        break
    }
}
if ($null -eq $Proposal) {
    Write-Warning 'No shared experimental configuration passed. Review the frozen trials.'
} else {
    Save-Lm02Json $Proposal (Join-Path $Logs 'context-proposal.json')
    $Proposal | Select-Object Context,OutputReserve
}
```

### Expected outputs and interpretation

| Output | Interpretation |
| --- | --- |
| `data/cache/candidates/preflight/pilot_pr52_01398f3184e7/<run-id>/MANIFEST.json` | Authoritative when its SHA-256 matches the trusted digest. Check the pinned model and source digests, exact rendered-message hashes, config, toolchain and host, per-question outcomes, check flags, counts and stop reason. |
| `candidates.jsonl` and `attempts.jsonl` in each frozen run | The manifest hashes these files. Candidates carry raw completions, schema/grammar status, input and output token telemetry and `/api/ps` placement and context. `input_budget_exceeded` means the reported count leaves too little room for the requested output reserve. An explicit `ContextRejected` attempt has no completion or token count. Use the count from a larger passing configuration for that assignment. A partial run without a published manifest is interrupted evidence. Preserve it and use a fresh ID on retry. |
| `preflight_checks.jsonl` in each frozen run with checks | Contains the synthetic overflow rejection evidence and the cold deterministic repeat. A repeat passes when the output bytes and prompt-token counts match and the repeated output remains structurally valid. This checks one schema-valid prompt per full trial. |
| `outputs/preflight/<stamp>/pilot-inputs.json`, `inventory.json`, `*-result.json`, `*-verified.json`, `context-trials.json`, `*-schema-trials.json`, `context-proposal.json` | Supplementary PowerShell records. Use the run ID and digest to reopen frozen evidence. `context-proposal.json` appears only if the experimental checks reach a provisional setting. |
| `<run-id>-tokens.csv` | Supplementary view of all assigned question IDs, statement types, counted prompt and output tokens, effective context and outcomes. Blank counts indicate missing measurement. The three `BalanceSheet*` fields in `context-trials.json` summarize measured balance-sheet coverage and range. |
| `gpu-baseline.csv`, `system-memory.csv`, `<run-id>-gpu.csv`, `<run-id>-gpu-peaks.json`, `<run-id>-gpu.stderr.log` | Supplementary equipment and sample records. `PeakMiB` is the largest sampled device-wide value by GPU UUID. Compare `FreeAtPeakMiB` with an agreed VRAM margin, inspect sampler errors and confirm coverage across the trial. `/api/ps` per-response `size_vram == size > 0` for the sole model is the frozen placement check. `ollama ps` while it is resident can corroborate `100% GPU`. |

An exit code of 0 indicates the runner finished without a run-level stop or terminal request failure. Exit 1 can produce complete frozen diagnostics. Exit 2 means the command could not complete normally. Preserve whatever exists and investigate before starting a fresh run. If a digest fails to verify, exclude that result from selection until the discrepancy is resolved. Frozen artifacts and verified manifest digests govern readiness and reconciliation. Keep raw caches and backend error bodies local under the D-10 handoff controls.

### Selection and fallback

- Locate all 20 cold prompt counts for **each** model at a passing shared setting. Check that each model has 10 measured balance sheets and compare the measured minimum and maximum with the 15–19K estimate. Treat rejected or unattempted rows as gaps. Investigate token-count differences for identical model/message hashes on passing settings.
- Select the smallest tested common context with `prompt_tokens + num_predict < num_ctx` for all 40 pairs, exact effective context, unchanged message hashes and full GPU placement throughout. Review the sampled VRAM peak and headroom on participating GPUs, successful overflow rejection, absence of truncation and OOM, stable repeat results and structured-schema probes. Inspect all prompt-JSON parse statuses and record the actual success count. Individual structurally invalid completions remain evidence for D-05/D-06 review.
- Start with the experimental `1024`-token reserve and use `2048` trials as needed. The command screens for at least `256` unused output tokens above the longest observed completion. Review any length stop or near-cap completion with the team. A larger reserve or a server-side change requires a fresh full-roster trial under the revised settings. If Ollama clamps a trial, use the exact effective context from the verified records, then repeat the intended configuration after correcting the server setup. Review skipped contexts and any hardware limitations before calling a context the smallest feasible setting.
- If all tested settings fail, report the first constraint for each model and present two options for team review. A suitable host could run the unchanged prompts. A lossless compact table could declare columns once and encode repeated item metadata once per item, with explicit year columns and each cell's exact value, unit and any distinct labels preserved. Keep original order, missing-cell semantics, ticker, statement, table ID, scope, years and the full question. Require a round trip to the pinned source and new rendered-message hashes before repeating the matrix. The current implementation renders the complete canonical tables.

## Official registry and downstream handoff after approvals

Before any official execution, the team custodian records each authorized run ID and model in a separately controlled ledger before responses are visible. Retain every allocated run directory that starts, including failures and interruptions, and consolidate all official directories for this dataset under the same cache root before closing the registry. The custodian checks the full ledger, confirms every run that started is represented, and distributes the final registry SHA-256 independently through the private team channel. Keep archived registry versions and their digests. Reconcile after official writers have stopped.

The registry is UTF-8 JSON without a BOM. The version `official_run_registry/2-template` marks the non-launchable public draft. For v2 admission, the authorized custodian finalizes a private copy as `official_run_registry/2` and supplies its digest independently. The [student confirmation](ISSUE_14_D05_DECISION_PROPOSAL.md#approval-reference) is the current D-05 approval reference for the tested configuration. Historical `official_run_registry/1` ledgers can still reconcile v1 artifacts with their original prompt and assignment identity. [Registry template and verification commands](ISSUE_14_OFFICIAL_LAUNCH.md#custodian-checklist-and-launch-registry)

- The v2 root fields are `version`, `dataset_version`, `dataset_source_sha256`, `assignment_list_hash`, `prompt_version`, `prompt_hash`, `d05_approval_ref`, `preflights` and `runs`. Use the actual team decision reference and the approved roster fingerprints. `preflights` maps each pinned model tag to an approved `run_id` and `manifest_hash`. Together the two verified preflight manifests pin the full model, backend, inference settings, host and contracts. The client validates the reference against the independently trusted registry. The reference's authenticity comes from the team's decision and the custodian, outside the runner.
- Each entry in `runs` has `run_id`, `model_id`, `manifest_hash`, `supersession` and `admission_registry_sha256`. For a newly pre-registered pending entry, the final three fields are null. Archive the byte-exact launch registry and distribute its SHA-256 independently. After the run is frozen, enter the verified `manifest_hash` and the exact launch registry SHA-256 from its `official_admission` record. For an interrupted run without a published manifest, the approved supersession entry records the launch registry SHA-256 and retains a null manifest hash. For a later replacement, pre-register the new ID in an updated trusted registry with the approved supersession, while retaining all launch snapshots and earlier entries.
- After separate launch approval and the reviewed change enabling official generation, use `run --split pilot` with the selected `--run-id`, `--model`, `--prompt-version gen_pilot_v2`, `--num-ctx 24576`, `--max-tokens 1024`, `--preflight-run-id`, `--preflight-manifest-hash`, `--registry`, `--expected-registry-hash` and `--d05-approval-ref`. It verifies both preflights and pending registration before backend setup. It checks live configuration and host before creating a run, and checks each official prompt token count against its preflight measurement. The official manifest records the D-05 reference, launch registry digest and an immutable hash of the configuration approval and both preflight pins. Reconciliation compares all three against the finalized trusted registry, in addition to preflight identity and on-disk inventory.

- In the finalized registry, exactly one frozen run per approved model has `supersession: null`. Its `manifest_hash` is the full `sha256:` digest approved by the custodian.
- Each approved superseded run supplies a `supersession` object with `replacement_run_id`, `approval_ref` and `reason`. Each replacement must be registered for the same model and the chain must end at its active run. Retain the manifest digest for a frozen superseded run. In the finalized registry, reserve `manifest_hash: null` for a preserved interrupted directory with no published manifest.
- Use `reconcile --registry <path> --expected-registry-hash <trusted-sha256>` after approval. It checks the registry bytes against the independently supplied digest, requires exact agreement with the official cache inventory, verifies every frozen entry (including superseded runs), and reports approved supersessions. Only the two active runs contribute to the 40-pair denominator. Moving a run out of the cache or leaving an extra run in it causes reconciliation to fail against the approved registry. The independent ledger is how the team accounts for runs performed elsewhere.

Reconciliation reports structural validity, numeric answers and structured abstentions separately. The approved threshold is at least 30 unique `OK` pairs out of 40. Structurally valid abstentions count and are also reported separately. Follow the [approved D-06 policy](ISSUE_14_OFFICIAL_LAUNCH.md#d-06-approved-policy) for incomplete runs, failures and supersessions. Use the custodian's approved private channel for the frozen artifacts, trusted manifest and registry digests, registry, reconciliation report and approved schemas. Cache JSONL stays out of Git. B0/B1/B2/P1 consume the same verified candidate artifacts and check evidence status, stop reason and assignment outcomes.

### B2 scoring blockers for Linh's review

`src.verifiers.b2_adapter.verify_b2(candidate, visible_context, verifier_version=...)` takes a candidate from `load_frozen_run` and its matching approved visible table. The adapter passes the stored `program` to B2 and retains its verdict and reason codes. It serializes the calculation trace with finite JSON and validates the joined verifier record. Direct B2 uses `read_candidate` after input isolation to admit candidate/0.1 and candidate/1.0. The shared verifier envelope still requires candidate/1.0 cache provenance. The upstream direct and CLI legacy tests and the two new versioned admission tests passed.

The following cases use hypothetical inputs and the merged executor. Run this offline in the synchronized worktree. The command writes only a temporary mock cache beneath the sibling worktree's ignored `outputs` directory.

```powershell
Set-Location -LiteralPath 'C:\HCMUS\NLP\Final\lm02-issue14-upstream'
$Py = (Resolve-Path -LiteralPath '..\lm02-vietnamese-fin-verification\outputs\issue14-py3119\Scripts\python.exe').Path
New-Item -ItemType Directory -Force -Path .\outputs | Out-Null
@'
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from src.generation.cache import load_frozen_run, run_path
from src.generation.contracts import sha256
from src.generation.input_builder import DATASET_VERSION
from src.generation.parse_output import parse_output
from src.generation.run_generation import MOCK_MODEL, main
from src.verifiers.calculation import answer_matches, execute, run_b2

with TemporaryDirectory(dir="outputs", prefix="b2-synthetic-") as scratch:
    assert main(["run", "--model", MOCK_MODEL, "--run-id", "b2", "--limit", "1"], root=Path(scratch)) == 0
    path = run_path(Path(scratch), "mock", DATASET_VERSION, "b2")
    digest = sha256((path / "MANIFEST.json").read_bytes())
    template = load_frozen_run(path, expected_manifest_hash=digest)[2][0]

def candidate(answer, unit, scale, expression):
    raw = json.dumps(dict(answer=answer, unit=unit, scale=scale, evidence=[],
                          expression=expression, explanation_vi=""))
    return {**template, **parse_output(raw), "raw_output": raw}

try:
    print("Oversized integer:", execute({"const": 10**400}, {}))
except OverflowError:
    print("Oversized integer: uncaught OverflowError")

context = {"rows": [{"item_code": "synthetic_assets", "year": 2025, "value": 1e300, "unit": "VND"}]}
scaled = candidate(1, "VND", "unit", "[synthetic_assets|2025] / 1e9 * 1e10")
result = run_b2(scaled, context)
print("Normalized overflow:", result["verdict"], result["details"].get("computed"))

pct = candidate(19.0, "percent", None, "19.37")
print("Written precision:", run_b2(pct, {"rows": []})["verdict"],
      "matches with original 19.0 token:", answer_matches("percent", 19.37, 19.0, answer_text="19.0")[0])
'@ | & $Py -B -X utf8 -
if ($LASTEXITCODE -ne 0) { throw 'Synthetic B2 reproduction failed' }
```

| Current result | Proposed change for Linh's approval |
| --- | --- |
| The oversized integer raises `OverflowError` from the direct executor. | Check representable magnitude or catch overflow before `math.isfinite` and float conversion in standalone program, expression and cell admission. Return the appropriate existing `INVALID_EXPR` or `NON_FINITE` result according to the stage. |
| The scaled case prints `ACCEPT inf` even though its individual inputs and computed value at the program scale are finite. | Guard value, scale and normalized products, including the scaled answer and tolerance inputs, before comparison or output serialization. Route non-finite computation through the existing `CALC_ERROR` path. |
| B2 accepts the percent case while the tolerance helper rejects it given the written token `19.0`. | Take the original answer token from the JSON object admitted by the generator parser and pass it as `answer_text`. Preserve exponent and trailing-zero semantics and use Formula Policy v1.1's half-unit rule for percentage points. Keep the 0.5% relative money tolerance and B2's magnitude comparison. |

These separate issues still block official B2 scoring and label alignment. They are outside the approved admission patch. The generator preflight checks generation and runtime evidence independently of B2.

## Approved decisions and launch conditions

D-05, D-06, D-07, D-08, D-10 and D-13 are approved according to the student's explicit confirmation. The [consolidated decision record](ISSUE_14_D05_DECISION_PROPOSAL.md) distinguishes accepted historical diagnostics, the approved configuration and the subsequent launch-preparation authorization. The reviewed enablement is applied. The [launch sequence](ISSUE_14_OFFICIAL_LAUNCH.md#authorization-revision-and-ci-sequence) still requires the exact green revision, frozen host and environment, and the custodian's finalized registry and independently distributed digest.
