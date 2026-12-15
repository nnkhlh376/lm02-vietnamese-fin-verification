# Issue #14 controlled official launch

**Pre-commit checkpoint.** Claude Code returned **ACCEPT WITH CONDITIONS** and closed the five original findings. The student-reported D-05 configuration acceptance, explicit D-06 policy approval and separate authorization to prepare the launch are recorded. The reviewed enablement is applied in the working tree. Official student execution still needs the committed revision with green CI and the custodian's trusted registry. [Launch-preparation approval](ISSUE_14_D05_DECISION_PROPOSAL.md#official-launch-finalization-approval) · [Verified preflight](ISSUE_14_PREFLIGHT_REPORT.md#approved-configuration)

## Configuration lock

| Item | Locked value |
| --- | --- |
| Split and dataset | `pilot`, `pilot_pr52_01398f3184e7`. Source `sha256:e70b6bafc8a9fa8fd945b0b0a29e003eeb46c7f8c252605bfc8456eb112d7a4a`. |
| Assignments | 20 ordered questions per model, 40 unique pairs. Roster `sha256:001d4abb75ca8fa4c70c8cf5786dc8e89898805b17bdb2d5a0ac6772f25f0e89`. |
| Prompt | `gen_pilot_v2`, `sha256:40e7d9b1d64631ba7aad717b70eee21c6894a49d5322e4822ccefea09cc01cda`. |
| Qwen3.5 9B | `qwen3.5:9b`, `sha256:56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90`. |
| Gemma 4 E4B | `gemma4:e4b-it-q4_K_M`, `sha256:dc35e8d9c6061baa6f0fa870975ab6932e2542b579b13ea0f199fa4bb7300c9c`. |
| Inference | Both `Q4_K_M` on Ollama `0.40.22`, context 24,576, maximum output 1,024, temperature 0, seed `20261209`, `think=false`, non-streaming, `truncate=false`, `shift=false`, Prompt-JSON with deterministic validation. Preserve all other manifest settings and model defaults. |
| Qwen preflight | `20261215-010448-1386537-qwen-v2-roster`, `sha256:c3baacac563f87bfc43dd0f63a37a82e126109ff45f4dcccb763110f598decc6`. |
| Gemma preflight | `20261215-010448-1386537-gemma-v2-roster`, `sha256:f73db29941aefdea0bff830248ac25d0f9c94c4b84853e4d309e8b38e22a01cb`. |

The full pins come from the verified roster manifests. The non-launchable [registry template](ISSUE_14_OFFICIAL_REGISTRY_TEMPLATE.json) records the exact configuration through those two manifests. The admission path checks their full model, backend, settings, host, contracts and Qwen gate against the requested launch. The full-roster preflight remains **40/40 structurally valid, 38 numeric answers and two structured abstentions**. The official pilot will have separate run identities and results.

**Freeze the host and shell through both official freezes.** Keep `Windows-10-10.0.26300-SP0`, Python `3.11.9`, NVIDIA GeForce RTX 5070 Ti Laptop GPU (12,227 MiB), driver `591.59`, the reviewed Ollama binary, model weights, templates and advertised defaults. Keep `OLLAMA_CONTEXT_LENGTH=8192` as the server default, `OLLAMA_MAX_LOADED_MODELS=1` and `OLLAMA_NUM_PARALLEL=1`, with `OLLAMA_FLASH_ATTENTION` and `OLLAMA_KV_CACHE_TYPE` unset in both processes. Each official request still uses `num_ctx=24576`. Use the same dedicated local server on `127.0.0.1:11434`; keep other Ollama clients idle. If anything drifts, stop and bring the discrepancy to the team. Any requalification needs separately authorized preflight evidence and new trusted pins.

## D-06 approved policy

1. Use a fixed denominator of **40 assigned model-question pairs**. Require **at least 30 structurally valid unique pairs**. Structurally valid abstentions count in `parsed_ok`; report them separately from numeric answers and other null answers. Financial correctness and evidence grounding remain separate measures.
2. Keep all failures, interrupted directories, raw attempts and unattempted slots. Preserve original and replacement runs when a supersession is authorized.
3. Keep the approved transport policy. HTTP 500 is terminal for that request. The runner may finish other assigned slots, but the launch procedure stops at the failed run and preserves its results. Reissuing a terminal request requires team review.
4. Supersession requires explicit authorization, a recorded reason, same-model replacement, a newly pre-registered ID, and complete provenance in the registry. Keep the original launch snapshot and record the frozen manifest and launch registry digests wherever applicable.
5. Below 30, stop for team review with the original denominator and preserved evidence. Do not selectively regenerate candidates. Review any incomplete run or backend failure before continuing to the next model or treating its results as accepted.

The user explicitly approved these terms in *Issue #14 — Official Launch Finalization*. The reconciliation fields `proposed_minimum` and `meets_proposed_count` retain their existing names and report the approved numeric rule. The `answer_forms` aggregate, per-run totals and per-pair fields come from verified records. Superseded counts are reported separately and do not inflate the denominator. [Approval reference](ISSUE_14_D05_DECISION_PROPOSAL.md#official-launch-finalization-approval)

## Authorization, revision and CI sequence

1. Keep the recorded launch-preparation authorization and confirmed D-06 terms with the separate D-05 configuration approval. The team still needs to designate the D-10 custodian and private handoff channel. The preparation authorization is separate from executing a live run. [Decision record](ISSUE_14_D05_DECISION_PROPOSAL.md#official-launch-finalization-approval)
2. The reviewed one-line runtime enablement is applied in `src/generation/run_generation.py`. The simulated test fixture sets its own starting gate state so tests still cover both gate positions. Inference settings and generation logic retain the reviewed implementation.

   ```diff
   -OFFICIAL_PILOT_ENABLED = False
   +OFFICIAL_PILOT_ENABLED = True
   ```

3. Fetch and inspect `origin/main`, then review and commit the approved implementation, tests, documentation and template on `long/14-upstream-review` using the explicit path allowlist below. Keep operational registries, raw caches, test logs, credentials and private authorization material out of the commit.
4. Verify the exact branch-head commit offline and obtain green GitHub Actions `CI` on the PR merge result. Record the branch-head SHA, inspected base SHA, branch-head test log and successful CI job URL. [GitHub Actions pull request event](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#how-the-merge-branch-affects-your-workflow)
5. The custodian finalizes and independently distributes the trusted launch registry SHA-256. Check the live host and client environment against the frozen preflights. Use the exact recorded commit in a clean checkout with the verified preflight cache available.
6. Run Qwen, verify its freeze and record custody, then run Gemma. Reconcile using the independently distributed final ledger digest. Claude Code’s completed re-review is one prerequisite in this sequence.

### Student PowerShell — fetch and inspect the publication base

Run these publishing steps as the student after this checkpoint, in one PowerShell session. The first block updates and inspects the remote-tracking ref without integrating it. Review the upstream-only commits and affected paths before staging. If upstream changes affect the reviewed scope or launch pins, pause for team review.

```powershell
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath 'C:\HCMUS\NLP\Final\lm02-issue14-upstream'
$Branch = 'long/14-upstream-review'
$Current = & git branch --show-current
if ($LASTEXITCODE -ne 0 -or $Current -cne $Branch) { throw 'Wrong branch' }
& git fetch --no-tags origin 'refs/heads/main:refs/remotes/origin/main'
if ($LASTEXITCODE -ne 0) { throw 'Cannot fetch origin/main' }
$MainRevision = & git rev-parse refs/remotes/origin/main
if ($LASTEXITCODE -ne 0 -or $MainRevision -cnotmatch '^[0-9a-f]{40}$') { throw 'Cannot record origin/main' }
& git --no-pager log --oneline --left-right 'HEAD...origin/main'
if ($LASTEXITCODE -ne 0) { throw 'Cannot inspect branch divergence' }
& git --no-pager diff --name-status 'HEAD...origin/main'
if ($LASTEXITCODE -ne 0) { throw 'Cannot inspect upstream paths' }
"Inspected origin/main $MainRevision"
```

### Student PowerShell — stage and inspect the reviewed commit

Begin with an empty index on the exact branch and review the staged diff before the commit block. The allowlist is the complete 29-file Issue #14 change against `ac9d2bf`. The non-launchable template can be committed. The operational registry and all private receipts remain under ignored `outputs/`. The manifest cache remains under ignored `data/cache/`.

```powershell
$CurrentIndex = @(& git diff --cached --name-only)
if ($LASTEXITCODE -ne 0 -or $CurrentIndex.Count -ne 0) { throw 'Review the existing index first' }
$CommitPaths = @(
    '.gitattributes',
    'docs/ISSUE_14_D05_DECISION_PROPOSAL.md',
    'docs/ISSUE_14_OFFICIAL_LAUNCH.md',
    'docs/ISSUE_14_OFFICIAL_REGISTRY_TEMPLATE.json',
    'docs/ISSUE_14_PHASE_A.md',
    'docs/ISSUE_14_PHASE_B.md',
    'docs/ISSUE_14_PREFLIGHT_REPORT.md',
    'schemas/candidate_schema.json',
    'schemas/candidate_schema_v0.1.json',
    'schemas/fixture_qa_input_schema.json',
    'schemas/generator_output_schema.json',
    'schemas/pilot_qa_input_schema.json',
    'schemas/verifier_output_schema.json',
    'src/generation/cache.py',
    'src/generation/contracts.py',
    'src/generation/input_builder.py',
    'src/generation/ollama_client.py',
    'src/generation/parse_output.py',
    'src/generation/prompts/gen_pilot_v1.txt',
    'src/generation/prompts/gen_pilot_v2.txt',
    'src/generation/prompts/gen_v1.txt',
    'src/generation/run_generation.py',
    'src/verifiers/b2_adapter.py',
    'src/verifiers/calculation.py',
    'tests/fixtures/qa_inputs_phase_a.jsonl',
    'tests/test_candidate_schema.py',
    'tests/test_generation_phase_a.py',
    'tests/test_generation_phase_b.py',
    'tests/test_issue14_sync.py'
)
function Assert-I14Index {
    $Staged = @(& git diff --cached --name-only --no-renames)
    if ($LASTEXITCODE -ne 0 -or $Staged.Count -ne $CommitPaths.Count -or
        @(Compare-Object $CommitPaths $Staged -CaseSensitive).Count -ne 0) {
        throw 'The staged set differs from the reviewed Issue #14 allowlist'
    }
    & git diff --cached --check
    if ($LASTEXITCODE -ne 0) { throw 'Staged diff failed whitespace checks' }
}
& git add -- @CommitPaths
if ($LASTEXITCODE -ne 0) { throw 'Allowlisted staging failed' }
Assert-I14Index
& git --no-pager diff --cached --stat
& git --no-pager diff --cached
```

### Student PowerShell — commit, push and verify CI

Use the same PowerShell after reviewing the staged patch. Publishing and CI verification require GitHub CLI authenticated to the repository. Keep Issue #14 open until the genuine pilot, reconciliation and candidate handoff are complete. Record the emitted `BranchHead`, `InspectedBase`, `BranchHeadLog`, `PullRequest` and `PrMergeCiJob` for the custodian. [GitHub CLI PR creation](https://cli.github.com/manual/gh_pr_create) · [GitHub CLI PR checks](https://cli.github.com/manual/gh_pr_checks) · [GitHub CLI PR view](https://cli.github.com/manual/gh_pr_view)

```powershell
Assert-I14Index
& git commit -m 'Finalize Issue #14 official pilot launch readiness' `
    -m 'Preserve the reviewed v2 lock and frozen evidence. Apply version-aware B2 admission and document the approved D-06 policy and trusted registry workflow.'
if ($LASTEXITCODE -ne 0) { throw 'Commit failed' }
```

Verify the exact clean branch-head commit offline before publishing. The PR check will verify a different checkout, GitHub’s synthetic merge result against `main`.

```powershell
$Revision = & git rev-parse HEAD
if ($LASTEXITCODE -ne 0 -or $Revision -cnotmatch '^[0-9a-f]{40}$') { throw 'Cannot record the commit SHA' }
$Dirty = & git --no-optional-locks status --porcelain
if ($LASTEXITCODE -ne 0 -or $Dirty) { throw 'Resolve remaining worktree changes before publishing' }
$Py = (Resolve-Path -LiteralPath '..\lm02-vietnamese-fin-verification\outputs\issue14-py3119\Scripts\python.exe').Path
$PyVersion = & $Py -B -c 'import platform; print(platform.python_version())'
if ($LASTEXITCODE -ne 0 -or $PyVersion -cne '3.11.9') { throw 'Use the reviewed Python 3.11.9 environment' }
$VerificationDir = (New-Item -ItemType Directory -Force -Path 'outputs\verification\issue14-branch-head').FullName
$VerificationRun = Join-Path $VerificationDir "$Revision-$(Get-Date -Format 'yyyyMMdd-HHmmss-fffffff')"
$BranchHeadLog = "$VerificationRun.txt"
$PriorAutoload = $env:PYTEST_DISABLE_PLUGIN_AUTOLOAD
try {
    $env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
    $Results = @(& $Py -B -X utf8 -m pytest -p no:cacheprovider -vv --basetemp "$VerificationRun-tmp")
    $TestExit = $LASTEXITCODE
} finally {
    $env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = $PriorAutoload
}
[IO.File]::WriteAllLines($BranchHeadLog, [string[]](@("Branch-head SHA $Revision", "Python $PyVersion") + $Results + @("Exit code $TestExit")), [System.Text.UTF8Encoding]::new($false))
if ($TestExit -ne 0) { throw "Branch-head verification failed. See $BranchHeadLog" }
```

Push the verified branch head and find or create its PR. If reusing an existing PR, replace any closing reference to Issue #14 with `Refs #14` in its body before a merge.

```powershell
$GitHubRepo = 'nnkhlh376/lm02-vietnamese-fin-verification'
$PushUrl = & git remote get-url --push origin
if ($LASTEXITCODE -ne 0 -or $PushUrl -cnotin @("https://github.com/$GitHubRepo.git", "git@github.com:$GitHubRepo.git")) {
    throw 'Unexpected origin push URL'
}
Get-Command gh -ErrorAction Stop | Out-Null
& gh auth status --hostname github.com
if ($LASTEXITCODE -ne 0) { throw 'Authenticate GitHub CLI first' }
& git push --set-upstream origin "HEAD:refs/heads/$Branch"
if ($LASTEXITCODE -ne 0) { throw 'Feature branch push failed' }

$OpenJson = & gh pr list --repo $GitHubRepo --head $Branch --base main --state open --limit 2 --json number
if ($LASTEXITCODE -ne 0) { throw 'Cannot inspect existing pull requests' }
$OpenPrs = ($OpenJson -join "`n") | ConvertFrom-Json
$OpenPrs = @($OpenPrs | Where-Object { $null -ne $_ })
if ($OpenPrs.Count -gt 1) { throw 'More than one matching pull request' }
if ($OpenPrs.Count -eq 0) {
    $PrBody = Join-Path (New-Item -ItemType Directory -Force -Path 'outputs\official-issue14').FullName 'pr-body.md'
    $Description = @'
Refs #14

Finalize the independently reviewed v2 pilot configuration, version-aware B2 admission, D-06 reporting and the trusted registry workflow. Preserve the frozen preflight results. Keep Issue #14 open through genuine-pilot execution, reconciliation and candidate handoff. Downstream B2 scoring is a separate checkpoint.
'@
    [IO.File]::WriteAllText($PrBody, $Description, [System.Text.UTF8Encoding]::new($false))
    & gh pr create --repo $GitHubRepo --base main --head $Branch --title 'Finalize Issue #14 official pilot launch readiness' --body-file $PrBody
    if ($LASTEXITCODE -ne 0) { throw 'Pull request creation failed' }
}
```

Verify PR merge-result CI separately. The `pull_request` workflow uses the default `actions/checkout` ref, so a passing `CI / test` applies to GitHub’s synthetic merge result. The PR’s `headRefOid` identifies the student’s branch head and the local log verifies that checkout. If `main` has moved since inspection, fetch and review the updated base and confirm a green check for the refreshed merge result. If checks have yet to appear, rerun this block after they are queued. [GitHub Actions merge-ref behavior](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#how-the-merge-branch-affects-your-workflow)

```powershell
function Get-I14PullRequest {
    $Json = & gh pr view $Branch --repo $GitHubRepo --json 'number,state,baseRefName,baseRefOid,headRefName,headRefOid,url'
    if ($LASTEXITCODE -ne 0) { throw 'Cannot verify the pull request' }
    $CurrentPr = ($Json -join "`n") | ConvertFrom-Json
    if ($CurrentPr.state -cne 'OPEN' -or $CurrentPr.baseRefName -cne 'main' -or
        $CurrentPr.headRefName -cne $Branch -or $CurrentPr.headRefOid -cne $Revision) {
        throw 'Pull request does not point to the exact committed revision'
    }
    if ($CurrentPr.baseRefOid -cne $MainRevision) { throw 'PR base moved. Fetch and inspect origin/main again.' }
    $CurrentPr
}
$Pr = Get-I14PullRequest
& gh pr checks $Pr.number --repo $GitHubRepo --watch --fail-fast
if ($LASTEXITCODE -ne 0) { throw 'CI has not passed for launch' }
$CiJson = & gh pr checks $Pr.number --repo $GitHubRepo --json 'workflow,name,event,bucket,link'
if ($LASTEXITCODE -ne 0) { throw 'Cannot verify final CI state' }
$AllChecks = ($CiJson -join "`n") | ConvertFrom-Json
$CiJob = @($AllChecks | Where-Object { $_.workflow -ceq 'CI' -and $_.name -ceq 'test' -and $_.event -ceq 'pull_request' })
if ($CiJob.Count -ne 1 -or $CiJob[0].bucket -cne 'pass' -or -not $CiJob[0].link) { throw 'Expected a green CI / test job' }
$Pr = Get-I14PullRequest
[pscustomobject]@{
    BranchHead=$Revision; InspectedBase=$MainRevision; BranchHeadLog=$BranchHeadLog
    PullRequest=$Pr.url; PrMergeCiJob=$CiJob[0].link
}
```

## Custodian checklist and launch registry

- Start from [the template](ISSUE_14_OFFICIAL_REGISTRY_TEMPLATE.json). Its `official_run_registry/2-template` version prevents admission even when its exact digest is supplied. The authorized custodian must finalize a private `official_run_registry/2` copy. Confirm the proposed run IDs or replace them with authorized unused IDs. Pending entries carry null `manifest_hash`, `supersession` and `admission_registry_sha256`.
- Check the full dataset, roster and prompt digests and both complete preflight pins against the configuration lock. Keep the template’s `d05_approval_ref`, which identifies the actual student confirmation. Keep the separately recorded launch authorization with the custodian’s launch material.
- Check that each pending official ID is unused and has no existing directory. Check every configured model identity against its frozen preflight. The initial-launch commands below expect exactly two pending rows. An interruption or approved replacement requires a separately reviewed registry snapshot and is outside this initial-launch block.
- Archive the byte-exact registry with the recorded revision and authorization. Independently distribute the `sha256:` value and the registry to the operator. Preserve the initial registry even when finalizing results. Recipient-side hashing checks consistency with the distributed value.

### Custodian PowerShell — prepare, then archive

Use the first block to prepare the non-launchable draft. Review and pre-register the two IDs. After authorization, verified branch-head tests and green PR merge-result CI, the authorized custodian runs the archive block to finalize the private copy as `official_run_registry/2`. Supply a private custodian directory through `$PrivateArchive`.

```powershell
Set-Location -LiteralPath 'C:\HCMUS\NLP\Final\lm02-issue14-upstream'
$Ops = (New-Item -ItemType Directory -Force -Path 'outputs\official-issue14').FullName
$Draft = Join-Path $Ops 'launch-registry.draft.json'
[IO.File]::Copy((Resolve-Path -LiteralPath 'docs\ISSUE_14_OFFICIAL_REGISTRY_TEMPLATE.json').Path, $Draft, $false)
```

```powershell
$PrivateArchive = '<absolute custodian archive directory>'
$PrivateArchive = (Resolve-Path -LiteralPath $PrivateArchive -ErrorAction Stop).Path
$LaunchPath = Join-Path $Ops 'launch-registry.json'
$Archived = Join-Path $PrivateArchive 'issue14-launch-registry.json'
$DraftRegistry = Get-Content -LiteralPath $Draft -Encoding utf8 -Raw | ConvertFrom-Json
if ($DraftRegistry.version -cne 'official_run_registry/2-template') { throw 'Expected the non-launchable draft' }
$DraftRegistry.version = 'official_run_registry/2'
$FinalBytes = [System.Text.UTF8Encoding]::new($false).GetBytes((ConvertTo-Json -InputObject $DraftRegistry -Depth 20) + "`n")
$ArchiveStream = [IO.File]::Open($Archived, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write)
try { $ArchiveStream.Write($FinalBytes, 0, $FinalBytes.Length) } finally { $ArchiveStream.Dispose() }
[IO.File]::Copy($Archived, $LaunchPath, $false)
'sha256:' + (Get-FileHash -Algorithm SHA256 -LiteralPath $Archived).Hash.ToLowerInvariant()
```

The custodian distributes the displayed SHA-256 independently. The launch file is UTF-8 without a BOM. Never edit an archived snapshot or reuse a previous directory for a retry.

## Student PowerShell — verify before generation

With launch prerequisites met, stop any tray server occupying port 11434 according to the [Phase B procedure](ISSUE_14_PHASE_B.md#1-start-the-dedicated-server). Keep this dedicated server PowerShell open through both verified freezes.

```powershell
$env:OLLAMA_HOST = '127.0.0.1:11434'
$env:OLLAMA_CONTEXT_LENGTH = '8192'
$env:OLLAMA_MAX_LOADED_MODELS = '1'
$env:OLLAMA_NUM_PARALLEL = '1'
Remove-Item -LiteralPath Env:OLLAMA_FLASH_ATTENTION, Env:OLLAMA_KV_CACHE_TYPE -ErrorAction SilentlyContinue
ollama serve
```

Use one fresh **client** PowerShell for all blocks below. Fill the three values from the recorded revision, the custodian's execution authorization record and the independently distributed **launch** registry hash. The student’s current preparation authorization is recorded separately. The model inspection in this block is metadata-only.

```powershell
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath 'C:\HCMUS\NLP\Final\lm02-issue14-upstream'
$Revision = '<full branch-head SHA verified offline and associated with the green PR>'
$LaunchAuthorization = '<execution authorization reference from the launch record>'
$TrustedLaunchHash = 'sha256:<independently distributed launch registry digest>'
if ($Revision -cnotmatch '^[0-9a-f]{40}$' -or $TrustedLaunchHash -cnotmatch '^sha256:[0-9a-f]{64}$' -or
    [string]::IsNullOrWhiteSpace($LaunchAuthorization) -or $LaunchAuthorization.StartsWith('<')) {
    throw 'Supply the recorded revision, separate authorization and trusted registry digest'
}
function Assert-I14Revision {
    $Head = & git rev-parse HEAD
    if ($LASTEXITCODE -ne 0 -or $Head -cne $Revision) { throw 'Wrong revision' }
    $Dirty = & git --no-optional-locks status --porcelain
    if ($LASTEXITCODE -ne 0 -or $Dirty) { throw 'Use the clean recorded revision' }
}
Assert-I14Revision
$Py = (Resolve-Path -LiteralPath '..\lm02-vietnamese-fin-verification\outputs\issue14-py3119\Scripts\python.exe').Path
$env:OLLAMA_CONTEXT_LENGTH = '8192'
$env:OLLAMA_MAX_LOADED_MODELS = '1'
$env:OLLAMA_NUM_PARALLEL = '1'
Remove-Item -LiteralPath Env:OLLAMA_FLASH_ATTENTION, Env:OLLAMA_KV_CACHE_TYPE -ErrorAction SilentlyContinue
$Ops = (Resolve-Path -LiteralPath 'outputs\official-issue14').Path
$RegistryPath = Join-Path $Ops 'launch-registry.json'
$TemplatePath = (Resolve-Path -LiteralPath 'docs\ISSUE_14_OFFICIAL_REGISTRY_TEMPLATE.json').Path
$CacheRoot = Join-Path (Get-Location).Path 'data\cache\candidates'
$Utf8 = [System.Text.UTF8Encoding]::new($false)

function Assert-I14Hash([string]$Path, [string]$Expected) {
    $Actual = 'sha256:' + (Get-FileHash -Algorithm SHA256 -LiteralPath $Path).Hash.ToLowerInvariant()
    if ($Actual -cne $Expected) { throw "SHA-256 mismatch for $Path" }
}

Assert-I14Hash $RegistryPath $TrustedLaunchHash
$Audit = @'
import platform
import os
import sys
from pathlib import Path
from src.generation import run_generation as g
from src.generation.cache import run_path
from src.generation.contracts import strict_json

registry_path, expected, template_path = sys.argv[1:]
if not g.OFFICIAL_PILOT_ENABLED:
    raise SystemExit('Official generation is disabled in this revision')
registry = g._official_registry(Path(registry_path), expected, reconciling=False)
template = strict_json(Path(template_path).read_text(encoding='utf-8'))
if template['version'] != 'official_run_registry/2-template':
    raise SystemExit('Expected the non-launchable public template')
template_lock = {**template, 'version': g.LOCKED_REGISTRY_VERSION}
if g._official_lock_hash(registry) != g._official_lock_hash(template_lock):
    raise SystemExit('Registry differs from the accepted lock and full preflight pins')
if len(registry['runs']) != 2 or any(
    row[key] is not None for row in registry['runs']
    for key in ('manifest_hash', 'supersession', 'admission_registry_sha256')
):
    raise SystemExit('Initial launch requires two pending registered runs')
if any(run_path(g.CACHE_ROOT, 'official', g.PILOT_VERSION, row['run_id']).exists() for row in registry['runs']):
    raise SystemExit('A registered run directory already exists. Preserve it and stop.')
official_dir = g.CACHE_ROOT / 'official' / g.PILOT_VERSION
if official_dir.exists() and any(official_dir.iterdir()):
    raise SystemExit('Existing official cache requires custodian review')
inputs, dataset, _, _ = g._dataset('pilot', 'gen_pilot_v2')
assignments = [g._assignment(item) for item in inputs]
preflights = g._locked_preflights(g.CACHE_ROOT, registry, assignments, dataset, g._contracts())
for model, (manifest, _, _) in preflights.items():
    _, backend, digest, config, model_runtime = g._configure(
        model, 'prompt_json', num_ctx=24576, max_tokens=1024, pilot=True,
    )
    identity = manifest['identity']
    environment = manifest['host']['client_ollama_environment']
    host = {'platform': platform.platform(), 'python': platform.python_version(), 'gpus': g._hardware(),
            'model_runtime': model_runtime, 'client_ollama_environment': {key: os.getenv(key) for key in environment}}
    if (backend, digest, config, host) != (identity['backend'], identity['model_digest'], identity['config'], manifest['host']):
        raise SystemExit(f'{model} differs from the frozen preflight configuration or host')
print('Both model identities, locked preflights, client environment and host verified')
'@
$EnvironmentCheck = & $Py -B -X utf8 -c $Audit $RegistryPath $TrustedLaunchHash $TemplatePath
if ($LASTEXITCODE -ne 0) { throw 'Environment or registry verification failed. Stop before generation.' }
$Registry = Get-Content -LiteralPath $RegistryPath -Encoding utf8 -Raw | ConvertFrom-Json
$Dataset = $Registry.dataset_version
$Logs = (New-Item -ItemType Directory -Path (Join-Path $Ops ('session-' + (Get-Date -Format 'yyyyMMdd-HHmmss-fffffff')))).FullName
[IO.File]::WriteAllLines((Join-Path $Logs 'launch-context.txt'), [string[]]@(
    $Revision, $LaunchAuthorization, $TrustedLaunchHash, $EnvironmentCheck
), $Utf8)

function Invoke-I14Json {
    param([string[]]$Command, [string]$Name)
    $OutputPath = Join-Path $Logs "$Name.json"
    $ErrorPath = Join-Path $Logs "$Name.stderr.log"
    if ((Test-Path -LiteralPath $OutputPath) -or (Test-Path -LiteralPath $ErrorPath)) { throw "Existing receipt for $Name" }
    $Previous = $ErrorActionPreference
    try {
        $ErrorActionPreference = 'Continue'
        $Lines = @(& $Py -B -X utf8 -m src.generation.run_generation @Command 2> $ErrorPath)
        $Code = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $Previous
    }
    $Json = $Lines -join "`n"
    [IO.File]::WriteAllText($OutputPath, $Json, $Utf8)
    [pscustomobject]@{ ExitCode = $Code; Document = if ($Json.Trim()) { $Json | ConvertFrom-Json } }
}

function Get-I14Entry([string]$Model) {
    $Entry = @($Registry.runs | Where-Object model_id -CEQ $Model)
    if ($Entry.Count -ne 1) { throw "Expected one pending launch row for $Model" }
    $Entry[0]
}

function Invoke-I14Model {
    param([string]$Model, [string]$Role)
    Assert-I14Revision
    Assert-I14Hash $RegistryPath $TrustedLaunchHash
    $Entry = Get-I14Entry $Model
    $Pin = $Registry.preflights.PSObject.Properties[$Model].Value
    $Run = Invoke-I14Json -Name "$Role-run" -Command @(
        'run','--split','pilot','--model',$Model,'--run-id',$Entry.run_id,'--prompt-version','gen_pilot_v2',
        '--num-ctx','24576','--max-tokens','1024','--preflight-run-id',$Pin.run_id,'--preflight-manifest-hash',$Pin.manifest_hash,
        '--registry',$RegistryPath,'--expected-registry-hash',$TrustedLaunchHash,'--d05-approval-ref',$Registry.d05_approval_ref
    )
    if ($Run.Document.manifest_hash -cnotmatch '^sha256:[0-9a-f]{64}$') {
        throw "No published manifest for $Role. Preserve the directory, receipts and error logs."
    }
    $Checked = Invoke-I14Json -Name "$Role-verified" -Command @(
        'verify','--namespace','official','--dataset-version',$Dataset,'--run-id',$Entry.run_id,
        '--expected-manifest-hash',$Run.Document.manifest_hash
    )
    $M = $Checked.Document
    if ($Checked.ExitCode -ne 0 -or $M.identity.model_id -cne $Model -or
        $M.assignment_list_hash -cne $Registry.assignment_list_hash -or $M.preflight_manifest_hash -cne $Pin.manifest_hash -or
        $M.official_admission.registry_sha256 -cne $TrustedLaunchHash -or
        $M.official_admission.d05_approval_ref -cne $Registry.d05_approval_ref) {
        throw "Official identity or digest mismatch for $Role. Preserve evidence and stop."
    }
    if ($Run.ExitCode -ne 0 -or $M.stop_reason -or $M.stats.assigned -ne 20 -or $M.stats.unattempted -ne 0 -or
        $M.stats.responses -ne 20) {
        throw "Incomplete or failed $Role run. Keep the verified evidence and request team review."
    }
    $M
}

function Write-I14RegistrySnapshot {
    param([string[]]$Models, [string]$Name)
    Assert-I14Hash $RegistryPath $TrustedLaunchHash
    $Snapshot = Get-Content -LiteralPath $RegistryPath -Encoding utf8 -Raw | ConvertFrom-Json
    foreach ($Model in $Models) {
        $Entry = $Snapshot.runs | Where-Object model_id -CEQ $Model
        $Role = if ($Model -ceq 'qwen3.5:9b') { 'qwen' } else { 'gemma' }
        $Receipt = Get-Content -LiteralPath (Join-Path $Logs "$Role-verified.json") -Encoding utf8 -Raw | ConvertFrom-Json
        $Recheck = Invoke-I14Json -Name "$Name-$Role" -Command @(
            'verify','--namespace','official','--dataset-version',$Dataset,'--run-id',$Entry.run_id,
            '--expected-manifest-hash',$Receipt.manifest_hash
        )
        $M = $Recheck.Document
        $Pin = $Registry.preflights.PSObject.Properties[$Model].Value
        if ($Recheck.ExitCode -ne 0 -or $M.identity.model_id -cne $Model -or
            $M.assignment_list_hash -cne $Registry.assignment_list_hash -or $M.preflight_manifest_hash -cne $Pin.manifest_hash -or
            $M.official_admission.registry_sha256 -cne $TrustedLaunchHash -or
            $M.official_admission.d05_approval_ref -cne $Registry.d05_approval_ref -or $M.stop_reason -or
            $M.stats.assigned -ne 20 -or $M.stats.unattempted -ne 0 -or $M.stats.responses -ne 20) {
            throw "Custodian recheck failed for $Role"
        }
        $Entry.manifest_hash = $M.manifest_hash
        $Entry.admission_registry_sha256 = $M.official_admission.registry_sha256
    }
    $SnapshotPath = Join-Path $Ops "$Name.json"
    if (Test-Path -LiteralPath $SnapshotPath) { throw "Existing registry snapshot $Name" }
    [IO.File]::WriteAllText($SnapshotPath, (ConvertTo-Json -InputObject $Snapshot -Depth 20) + "`n", $Utf8)
    $SnapshotPath
}
```

### Qwen, then custodian checkpoint, then Gemma

Run the Qwen block first. It immediately verifies and records the official manifest when the runner publishes one. The custodian then writes the progress snapshot; keep the byte-exact launch registry available for Gemma.

```powershell
$Qwen = 'qwen3.5:9b'
$Gemma = 'gemma4:e4b-it-q4_K_M'
$QwenFrozen = Invoke-I14Model -Model $Qwen -Role 'qwen'
$QwenFrozen | Select-Object manifest_hash, stats
```

```powershell
$QwenProgress = Write-I14RegistrySnapshot -Models @($Qwen) -Name 'registry-qwen-observed'
$QwenProgress
```

Only continue after Qwen and its custodian checkpoint pass. Both models use the same archived launch registry, pinned digest and verified code revision.

```powershell
if (-not $QwenFrozen -or -not $QwenProgress -or -not (Test-Path -LiteralPath $QwenProgress)) {
    throw 'Qwen verification and custodian checkpoint are required before Gemma'
}
$GemmaFrozen = Invoke-I14Model -Model $Gemma -Role 'gemma'
$GemmaFrozen | Select-Object manifest_hash, stats
```

### Custodian final registry and reconciliation

Recheck both freezes and populate the independent final ledger. The custodian archives this exact file under a new name and distributes its SHA-256 independently. The launch registry and interim ledger remain preserved.

```powershell
if (-not $GemmaFrozen) { throw 'Gemma verification is required' }
$FinalRegistry = Write-I14RegistrySnapshot -Models @($Qwen,$Gemma) -Name 'final-registry'
$PrivateArchive = (Resolve-Path -LiteralPath '<absolute custodian archive directory>').Path
$ArchivedFinal = Join-Path $PrivateArchive 'issue14-final-registry.json'
[IO.File]::Copy($FinalRegistry, $ArchivedFinal, $false)
'sha256:' + (Get-FileHash -Algorithm SHA256 -LiteralPath $ArchivedFinal).Hash.ToLowerInvariant()
```

Use the final digest received independently. This succeeds only after both active manifests verify against the finalized ledger. Review the three answer-form totals for structurally valid responses separately from malformed and missing responses.

```powershell
$TrustedFinalHash = 'sha256:<independently distributed final registry digest>'
$FinalRegistry = Join-Path $Ops 'final-registry.json'
Assert-I14Hash $FinalRegistry $TrustedFinalHash
$Reconciled = Invoke-I14Json -Name 'reconciliation' -Command @(
    'reconcile','--registry',$FinalRegistry,'--expected-registry-hash',$TrustedFinalHash
)
$Report = $Reconciled.Document
$Report | Select-Object assigned, parsed_ok, meets_proposed_count
$Report.answer_forms | Format-List
if ($Reconciled.ExitCode -ne 0 -or $Report.assigned -ne 40 -or -not $Report.all_assignments_attempted_and_no_stop -or
    -not $Report.meets_proposed_count) {
    throw 'Reconciliation needs team review. Preserve the report and all runs.'
}
```

### Candidate cache freeze and private handoff

The runner freezes files and publishes the manifest. Keep the original cache intact. After the team accepts reconciliation under the confirmed D-06 terms, create a local handoff copy with the custodian’s approved artifact set. This example includes full runs, the two registry snapshots, the three preflight dependencies, and supplementary verification receipts. Use it only if D-10 permits those files through its private handoff. Keep raw completions and attempts out of Git and public channels.

```powershell
if (-not $Report -or $Reconciled.ExitCode -ne 0 -or -not $Report.meets_proposed_count) { throw 'Reconciliation is required' }
Assert-I14Hash $FinalRegistry $TrustedFinalHash
Assert-I14Hash $RegistryPath $TrustedLaunchHash
$Package = (New-Item -ItemType Directory -Path (Join-Path $Logs 'candidate-handoff')).FullName
$PackageCache = Join-Path $Package 'cache'
foreach ($Namespace in @('official','preflight')) {
    $To = (New-Item -ItemType Directory -Force -Path (Join-Path $PackageCache "$Namespace\$Dataset")).FullName
    if ($Namespace -eq 'official') {
        $RunIds = (Get-Content -LiteralPath $FinalRegistry -Encoding utf8 -Raw | ConvertFrom-Json).runs.run_id
    } else {
        $RunIds = @($Registry.preflights.PSObject.Properties | ForEach-Object { $_.Value.run_id })
        $RunIds += 'expr-20261215-004426-7830598-QA_P0016-prompt_json'
    }
    foreach ($RunId in $RunIds) {
        Copy-Item -LiteralPath (Join-Path $CacheRoot "$Namespace\$Dataset\$RunId") -Destination $To -Recurse -ErrorAction Stop
    }
}
Copy-Item -LiteralPath $RegistryPath,$FinalRegistry -Destination $Package -ErrorAction Stop
Copy-Item -LiteralPath @('launch-context.txt','qwen-verified.json','gemma-verified.json','reconciliation.json' |
    ForEach-Object { Join-Path $Logs $_ }) -Destination $Package -ErrorAction Stop
$PackRegistry = Join-Path $Package 'final-registry.json'
Assert-I14Hash (Join-Path $Package 'launch-registry.json') $TrustedLaunchHash
$PackageReport = & $Py -B -X utf8 -c 'import sys; from pathlib import Path; from src.generation.run_generation import main; raise SystemExit(main(sys.argv[2:], root=Path(sys.argv[1])))' `
    $PackageCache reconcile --registry $PackRegistry --expected-registry-hash $TrustedFinalHash
if ($LASTEXITCODE -ne 0) { throw 'Package re-verification failed. Keep it local.' }
[IO.File]::WriteAllText((Join-Path $Package 'package-reconciliation.json'), ($PackageReport -join "`n"), $Utf8)
$Package
```

The custodian hands off the verified package through the approved private channel and distributes the trusted digests independently. The receiving party rechecks the digests before using candidate rows. The three separate B2 numeric defects still block official B2 scoring. [B2 scoring blockers](ISSUE_14_PHASE_B.md#b2-scoring-blockers-for-linhs-review)

### Fail-closed recovery

- On a host, model, prompt, input, registry or digest mismatch, stop and preserve the logs and directories. Do not adjust the accepted values to get past the check. Have the custodian or team resolve the discrepancy before any official request.
- On HTTP 500, CUDA or other backend failure, or a run that returns without complete assignments, preserve the result and verified manifest if one exists. Save stderr, launch snapshot and all on-disk evidence. The current invocation can record other assigned slots after a terminal response failure. Do not issue a new run or continue with the next model after the wrapper stops.
- An interrupted directory without a manifest is evidence of an interrupted allocation. Keep its registry row and original launch digest. If supersession is approved, preserve the directory, retain a null `manifest_hash`, add a signed-off reason and replacement ID, pre-register the replacement for the same model, and archive the new authorized snapshot. For a frozen failed run, keep its verified manifest hash as well. These are custodian decisions, outside the initial-launch commands.
- If the report is incomplete or below the confirmed threshold, retain all results and take the fixed 40-pair accounting to the team. No selective regeneration or automatic supersession.

## Preparation verification

**Local evidence.** Links under `../outputs/` point to gitignored files on the verification workstation. They remain available locally and are excluded from Git and PR checkouts.

At controlled preparation, 99 targeted tests passed. The PowerShell dry run used stubbed generation and verified Qwen-before-Gemma order, custodian snapshots, reconciliation and handoff. A failed Qwen run preserved its verification receipt and blocked Gemma. [Preparation tests](../outputs/verification/issue14-official-preparation/offline-pytest.txt) · [Launch dry run](../outputs/verification/issue14-official-preparation/powershell-dry-run.txt)

At final pre-commit verification, all **552 offline tests** passed on Python 3.11.9. The enabled CLI denied both models without registry inputs. With the untrusted template used only as an offline input, both paths reached a stubbed backend veto without launching. The 20 frozen manifests and 60 referenced files still matched their prior digests. All 169 parser replays matched, and the approved 40/40 structural result remained unchanged. The publication blocks passed a PowerShell dry run with Git and GitHub CLI stubbed. The audited 29-file allowlist excludes all operational caches, registries, credentials and verification artifacts. [Full test log](../outputs/verification/issue14-precommit/full-offline-pytest.txt) · [Frozen evidence and admission check](../outputs/verification/issue14-precommit/frozen-and-admission-check.txt) · [Commit scope](../outputs/verification/issue14-precommit/commit-scope-check.txt) · [Publication dry run](../outputs/verification/issue14-precommit/publication-dry-run.txt)

After the final cleanup, all **553 offline tests** passed on Python 3.11.9. The new test rejected the public template before backend setup even with the official gate enabled and the template’s exact SHA-256 supplied. All 20 frozen manifests and 60 referenced files still verify, and the full-roster result remains 40/40. In the stubbed PowerShell dry run, a moved PR base stopped verification, and custodian finalization converted only the private registry copy. [Local full test log](../outputs/verification/issue14-commit-ready/full-offline-pytest.txt) · [Local frozen evidence and template check](../outputs/verification/issue14-commit-ready/frozen-and-template-check.txt) · [Local PowerShell dry run](../outputs/verification/issue14-commit-ready/publication-dry-run.txt)
