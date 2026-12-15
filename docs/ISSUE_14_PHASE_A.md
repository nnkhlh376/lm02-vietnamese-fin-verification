# Issue #14 Phase A handoff

The [Phase B integration checkpoint](ISSUE_14_PHASE_B.md) records the pinned pilot export, resolved review findings and current student execution commands. The fixture workflow below documents Phase A.

Phase A extends the Issue #4 generator and cache contracts at baseline `7252241`. The candidate, verifier-output and fixture-input contracts are provisional. The local CLI accepts the four repository-authored hypothetical inputs. The official QA contract and dataset are Phase B dependencies.

## Code and contracts

| Component | Phase A behavior |
| --- | --- |
| `schemas/candidate_schema.json`, `schemas/candidate_schema_v0.1.json` | The new writer emits `candidate/1.0` with raw completion and thinking text, parsed fields, parse status and diagnostics, run identity, inference configuration, timing, token counts and attempts. It retains the existing cell, program, unit and scale vocabulary. `contracts.read_candidate` reads v0.1, including records with no version field, without fabricating provenance. |
| `schemas/generator_output_schema.json`, `parse_output.py`, `prompts/gen_v1.txt` | Vietnamese system prompt and six model-written fields. The parser validates their full Draft 2020-12 schema, converts the restricted expression to the existing program tree and keeps semantic and numerical choices as written. It records each allowed syntactic normalization and retains failed raw outputs. |
| `schemas/fixture_qa_input_schema.json`, `input_builder.py`, `tests/fixtures/qa_inputs_phase_a.jsonl` | Allowed root fields are `question_id`, `question_vi`, `table_id`, and `visible_context`. Visible context contains ticker, statement, scope, annual years, and rows with item code, Vietnamese label, year, value, unit and scale. Closed objects reject unexpected keys at every depth. The builder rejects duplicate cells and out-of-table years. Fixtures cover lookup, difference, growth and gross margin. |
| `ollama_client.py`, `run_generation.py` | The Ollama adapter subclasses the shared `ModelClient`. `ModelClient`, `GenerationConfig` and `MockModelClient` keep their existing interfaces. Ollama retries up to twice, five seconds apart, for transport failures. A terminal transport or backend failure has an attempt record and no candidate. Invalid completions are retained without retry. |
| `cache.py`, `contracts.py` | Uses V1.3 §7.4 canonical UTF-8 JSON and SHA-256 over the dataset/input, question, exact model/digest, backend, prompt, configuration and run identifier. Run paths are reserved exclusively. Repeated assignments and repeated run IDs fail. An interrupted, unfrozen folder is inspectable locally and needs a new run ID to collect new responses. |
| `schemas/verifier_output_schema.json` | Proposed common record for B0, B1, B2, P1 and the E3 variants. Uses Formula Policy verdicts, check statuses and reason codes. Scores have an open `score_type` with explicit method and calibration fields. B1 requires LLM provenance. Judge implementation and selection belong to Issue #23. |
| `tests/test_candidate_schema.py`, `tests/test_generation_phase_a.py` | Retains the v0.1 contract suite and covers v1.0 admission, migration compatibility, output handling, allowlist canaries, DEV/TEST membership, retries and cache integrity. |

Parser precedence follows Research V1.3. Blank content is `EMPTY`, then truncation is checked, then JSON syntax and schema. A nonempty completion can be `TRUNCATED`, `PARSE_ERROR`, `SCHEMA_INVALID` or `OK`. Failed statuses leave parsed fields empty. The original completion and runtime still show the failure, including a length stop on blank content. `OK` means structurally usable. The verifiers own evaluation of the answer, operands, period, formula, unit and evidence.

The fixture contract accepts free-form question and item text from the checked-in fixture. For official data, review the visible projection for answer hints embedded in allowed text. Split and source membership must be verified before the builder reads the approved DEV export.

## Local PowerShell commands

Run from the worktree root with the existing Python 3.11.9 environment described in [Phase B's Python setup](ISSUE_14_PHASE_B.md#python-and-offline-verification). If Ollama already runs with one model and one parallel request, keep that server. To start a dedicated instance, first exit the tray server and then run this in its own PowerShell window. Keep that window open while running preflight and generation.

```powershell
$env:OLLAMA_MAX_LOADED_MODELS = '1'
$env:OLLAMA_NUM_PARALLEL = '1'
$env:OLLAMA_CONTEXT_LENGTH = '8192'
ollama serve
```

In a second PowerShell window, capture the environment and inspect the actual prompt messages.

```powershell
$Py = (Resolve-Path -LiteralPath '..\lm02-vietnamese-fin-verification\outputs\issue14-py3119\Scripts\python.exe').Path
$PyVersion = (& $Py -c "import platform; print(platform.python_version())")
if ($LASTEXITCODE -ne 0 -or $PyVersion -ne '3.11.9') { throw 'Python 3.11.9 is required' }
$RunStamp = Get-Date -Format 'yyyyMMdd-HHmmss-fff'
$Logs = 'outputs\preflight'
New-Item -ItemType Directory -Force -Path $Logs | Out-Null

function Invoke-Lm02 {
    & $Py -m src.generation.run_generation @args
    if ($LASTEXITCODE -ne 0) { throw "Generation command exited with code $LASTEXITCODE" }
}

Invoke-Lm02 inventory | Tee-Object -FilePath "$Logs\$RunStamp-inventory.json"
Invoke-Lm02 render | Set-Content -Encoding utf8 "$Logs\$RunStamp-messages.json"
nvidia-smi --query-gpu=name,driver_version,memory.total,memory.used --format=csv |
    Tee-Object -FilePath "$Logs\$RunStamp-gpu.csv"
Get-CimInstance Win32_ComputerSystem | Select-Object TotalPhysicalMemory
```

The observed Ollama metadata for this checkout identifies the installed models below. A new run snapshots the current digest and refuses to load a different digest under an existing preflight identity.

| Exact installed tag | Full digest |
| --- | --- |
| `qwen3.5:9b` | `56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90` |
| `gemma4:e4b-it-q4_K_M` | `dc35e8d9c6061baa6f0fa870975ab6932e2542b579b13ea0f199fa4bb7300c9c` |

The Phase A inventory observed Ollama `0.40.21`, `Q4_K_M` and advertised `think: false` support. The requests used temperature 0, seed 20261209, context 8192, output limit 1024, non-streaming mode and no sampling-penalty overrides. For the current version pin and experimental context matrix, use the [Phase B preflight instructions](ISSUE_14_PHASE_B.md#student-only-live-preflight-after-d-05-authorization).

During the runs, monitor GPU memory in another window. Run `ollama ps` while a model is resident to confirm the processor column reads `100% GPU`. The CLI also captures `/api/ps` size and VRAM placement with each completed response.

```powershell
nvidia-smi --query-gpu=timestamp,utilization.gpu,memory.used,memory.total --format=csv -l 1
```

Run the real-model preflight and the optional small fixture feasibility batch from the same repository PowerShell window as the setup above. The prompt-JSON preflight freshly loads the model before every rendered fixture so it measures each input without a warmed prefix. The separate schema probe sends the full output schema and validates the raw response against that schema and the expression grammar. Record a failed probe for review. Prompt-JSON feasibility uses the prompt-JSON preflight.

```powershell
$Targets = [ordered]@{ qwen = 'qwen3.5:9b'; gemma = 'gemma4:e4b-it-q4_K_M' }
foreach ($Role in $Targets.Keys) {
    $Tag = $Targets[$Role]
    $Plain = "$RunStamp-$Role-preflight"
    $Schema = "$RunStamp-$Role-schema"
    $Batch = "$RunStamp-$Role-fixture"

    Invoke-Lm02 preflight --model $Tag --run-id $Plain
    Invoke-Lm02 verify --namespace fixture --run-id $Plain |
        Set-Content -Encoding utf8 "$Logs\$Plain-verified.json"

    & $Py -m src.generation.run_generation preflight --model $Tag --run-id $Schema --format-mode schema --limit 1
    $SchemaExit = $LASTEXITCODE
    if ($SchemaExit -eq 2) { throw "Structured-output preflight failed before verification for $Tag" }
    Invoke-Lm02 verify --namespace fixture --run-id $Schema |
        Set-Content -Encoding utf8 "$Logs\$Schema-verified.json"
    if ($SchemaExit -eq 1) { Write-Warning "Review the frozen schema probe for $Tag" }

    & $Py -m src.generation.run_generation run --model $Tag --run-id $Batch --preflight-run-id $Plain
    $BatchExit = $LASTEXITCODE
    if ($BatchExit -eq 2) { throw "Fixture generation failed before verification for $Tag" }
    Invoke-Lm02 verify --namespace fixture --run-id $Batch |
        Set-Content -Encoding utf8 "$Logs\$Batch-verified.json"
    if ($BatchExit -eq 1) { throw "Review the frozen fixture run for $Tag before continuing" }
}
```

Review `response_checks` in the verified JSON. Each fresh prompt should leave output headroom within the 7168-token input budget. The runner stops at the boundary conservatively and checks reported cached prompt tokens, model thinking output and GPU placement. A length stop is recorded explicitly. Schema-probe success means that response conformed to the full schema and restricted expression grammar. Four fixture assignments per model yield up to eight feasibility responses.

To check an offline run and see the format of its manifest, run the following.

```powershell
$Mock = "$RunStamp-mock"
Invoke-Lm02 run --model mock-phase-a --run-id $Mock
Invoke-Lm02 verify --namespace mock --run-id $Mock
```

## Reading and sharing a run

Runs write under `data/cache/candidates/<namespace>/<dataset_version>/<run_id>/`. Phase A uses the `mock` and `fixture` namespaces. The storage implementation reserves `official` for approved Phase B records. Each run contains `candidates.jsonl`, `attempts.jsonl` and `MANIFEST.json`. The manifest records configuration and file hashes, assignment and parse counts, attempt-level transport failure rate, terminal failure counts, unattempted inputs and end-to-end structural success over all assigned inputs. Attempt logs contain exception classes and byte-exact HTTP error bodies as Base64 when available. Keep backend error bodies local if they contain restricted material.

B0, B1, B2 and P1 can use `load_frozen_run(path, expected_manifest_hash=...)` with the same approved manifest digest. It checks both output files, identities and outcome totals before returning records. The CLI also accepts `--expected-manifest-hash sha256:<digest>`. A hash mismatch, a missing manifest or a nonempty `stop_reason` requires review before using results. `TRUNCATED` with `truncation=input` invalidates the configuration under the proposed V1.3 gate. Empty, invalid and truncated responses remain in the frozen data. An `OK` rate is a format-and-parser success rate.

The cache paths and log directory are ignored by Git. Share raw outputs only through the team-approved private channel once D-10 is resolved. Share the frozen manifest digest with consumers through the approved channel and verify it at load time.

## Phase B integration checklist

1. Obtain Nhân's approved visible-input schema and DEV dataset version. Confirm the approved field projection, item codes, table metadata, numeric representation, provenance and E1 eligibility with the owners.
2. Replace the fixture ingress through `input_builder.py` with an official allowlisted adapter. Keep fixture loading available for smoke tests. Re-run the nested canaries on the real projection with synthetic data.
3. Confirm disjoint company-level DEV and TEST membership with Nhân and Trang. Keep the TEST ingestion path closed until a team-approved lock pins dataset version, prompt, model digests, runtime and inference configuration.
4. Confirm D-05, D-06, D-07, D-08, D-10 and D-13. These cover inference approval, G1 counting and fixture eligibility, candidate failures in downstream evaluation, the verifier schema, sharing, and the official input contract and split. Confirm §7.2 failure routing with Trang and any verifier policy changes with Linh.
5. Rerender and measure the actual DEV prompts, including the longest ones on fresh models. Rerun fixture and approved DEV checks after changes to the adapter, prompt, backend or model. Freeze separate official runs on approved data and register the exact manifest digest for all downstream consumers.
6. Keep fixture feasibility results outside E1 and report them separately from the G1 evidence pending team approval. Evaluate correctness, natural error mix and verification outcomes after the relevant owners approve data and labels. Execute Judge work under Issue #23.
