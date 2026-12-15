# Issue #14 team decision record and frozen evidence

**Status recorded on 15 December 2026 (Vietnam time).** D-05, D-06, D-07, D-08, D-10 and D-13 are approved, as reported by the student in the Issue #14 finalization conversation. The explicit student confirmation below is the current approval reference. The record uses the date the confirmation was received and leaves the team's original decision date and external record identifiers unspecified.

## Approval reference

> I confirm that the team has approved D-05, D-06, D-07, D-08, D-10 and D-13, including the proposed B2 version-aware admission patch and the tested inference configuration.

**Source:** Student reply during *Issue #14 — Approved Remediation Finalization*, received 15 December 2026 (Vietnam time). The student directed that the reply serve as the current approval reference and be recorded as a student-reported team decision. Independent GitHub verification is unavailable. No external approval identifier or individual decision text was supplied.

The authority order is the instructor's requirements, the team's approved V7 decisions and protocol, `PROJECT_CONTEXT.md`, then the implementation. Research V1.3 documented the proposed 8,192 context, Ollama 0.40.21 and v1 prompt setting. The full-roster experiment used 24,576, Ollama 0.40.22 and `gen_pilot_v2`. The local frozen evidence shows that trials already ran on 14 December (v1, approximately 22:07–23:46) and 15 December (v2 targeted 00:19–00:45, v2 roster 01:04–01:15). All times are Vietnam time. Authorization contemporaneous with those trials remains undocumented in the sources reviewed.

## Official launch finalization approval

The *Issue #14 — Official Launch Finalization* instruction was received on **15 December 2026 (Vietnam time)**.

> The proposed D-06 counting, abstention, failure-handling, supersession and shortfall policies are approved.
>
> Separate authorization is granted to prepare the official genuine-pilot launch using the independently reviewed configuration.

This authorizes the reviewed one-line enablement and pre-commit verification at this checkpoint. Live inference and commit, push and merge actions remain outside this checkpoint. Historical trial authorization, D-05 configuration acceptance and execution of a future official run are distinct. [Approved D-06 policy](ISSUE_14_OFFICIAL_LAUNCH.md#d-06-approved-policy)

## Evidence, configuration and launch

1. **Historical diagnostic evidence.** The earlier *Targeted Independent Review Remediation* instruction explicitly accepted the experimental evidence after independent reproduction. Retain all listed trials as in-sample diagnostics, including failures and retries. Finalization leaves the historical authorization status unchanged and requests no new live trials.
2. **Final configuration.** The student separately confirmed team acceptance of the tested configuration in the [preflight report](ISSUE_14_PREFLIGHT_REPORT.md#approved-configuration), including the pinned models, prompt and decoding settings. The evidence at 24,576 records one model at a time and full GPU placement on the recorded host. The two full-roster manifests in the inventory carry the corresponding run identities and settings. Future DEV prompts require separate rendered-input budget checks.
3. **Official launch.** Claude Code completed its targeted re-review with **ACCEPT WITH CONDITIONS**. The launch-preparation approval above permits the reviewed enablement. Before student execution, record the green committed revision and have the designated custodian pre-register IDs, archive the launch registry and independently distribute its trusted digest. This checkpoint supplies the template and prepares the commands. [Launch prerequisites](ISSUE_14_OFFICIAL_LAUNCH.md#authorization-revision-and-ci-sequence)

## Other approved decisions

The student confirmation above covers every decision below. The implementation and existing documented constraints are preserved. The additional policy text or operational details shown here were outside the supplied confirmation.

| Decision | Recorded approval and implementation boundary |
| --- | --- |
| D-06 | The detailed terms were explicitly approved in *Official Launch Finalization*. At least 30 structurally valid unique candidates out of a fixed 40 are required. Structurally valid abstentions count and are reported separately. Retain failures and interrupted runs, keep the approved transport policy and require recorded authorization for any supersession. Stop for team review on a shortfall. [Approved policy](ISSUE_14_OFFICIAL_LAUNCH.md#d-06-approved-policy) |
| D-07 | Approval reported. The version-aware B2 admission patch is explicitly approved and applied. It admits candidate/0.1 and candidate/1.0 and preserves the calculation contract. Numeric changes and detailed failed-output policies are outside the supplied terms. |
| D-08 | Approval reported. Retain the existing verifier output contract and cache-identity binding. No revised verifier terms were supplied. |
| D-10 | Approval reported. Retain the private handoff and independent-digest requirements. The confirmation supplied no named custodian, channel or operational launch registry. Keep raw caches local. |
| D-13 | Approval reported. The existing exclusion of the ten prompt-development pilot companies from TEST and the separate DEV budget checks remain documented. No additional split membership or eligibility details were supplied. |

## Frozen evidence in scope

Every digest below was checked against the frozen manifest and all 60 manifest-listed files. “Completed” indicates a frozen run without a run-level stop. Check the report for parse failures and abstentions within those runs. Keep caches, raw outputs and error bodies local under D-10.

| Frozen run ID | Manifest digest | Recorded disposition |
| --- | --- | --- |
| `20261214-220730-5310533-qwen-8192-1024-scan` | `sha256:d24b84693514f857cf0561f963ba269b159a859c899bc2052963f92a933a8a03` | Context rejected |
| `20261214-221218-6299056-gemma-8192-1024-scan` | `sha256:f7b3ef1a6e70afc64c3429387262faebc02ab2e4311dbe61504715e20811a32b` | Context rejected |
| `20261214-221703-0388737-qwen-16384-1024-scan` | `sha256:078db1ee83b9632646facbd362257b504354a418812e9ec938464cfa1083deda` | Context rejected |
| `20261214-222049-4154130-gemma-16384-1024-scan` | `sha256:a8ffbcd6083f5a30313fc487fb2eb0b68cd7c37420980698325dc90515059122` | Context rejected |
| `20261214-222548-3421404-qwen-24576-1024-scan` | `sha256:718294667dc4aeb0f8030d47947f2cb1ad44d81ec1f924043520ff321ccc6b95` | Completed |
| `20261214-223214-6952121-gemma-24576-1024-scan` | `sha256:38fa7d98f0d340140bda03c4c26ffb648bcf3aa01b4d3a2f8e2f20350ae636cb` | Completed |
| `20261214-223940-8527751-qwen-32768-1024-scan` | `sha256:a448ce0465a4250e944b055e3af80c23bd6984389f81221f39ad575cb3daa79f` | Completed |
| `20261214-224519-6483254-gemma-32768-1024-scan` | `sha256:c45db19a18eaa474d5aa308e0417af0b3ec99b9f15299e1924b5325290390a77` | Completed |
| `20261214-234357-4652190-qwen-24576-1024-schema` | `sha256:997d5c17843945cb4c66b445149dfe198286f2ff6760a2934289077053f0c8fd` | Completed |
| `20261214-234448-9846606-gemma-24576-1024-schema` | `sha256:3900d2a3f6c5aa43918fd1580a99aea6150da863dc41357439735773bfca7546` | Output truncated |
| `20261214-234540-2807019-qwen-32768-1024-schema` | `sha256:7a51819427ff8e8d2e6a4f6c8e775768b11ea2e55965b4b6f3b5dd33420bb0f0` | Completed |
| `20261214-234632-2147815-gemma-32768-1024-schema` | `sha256:c711e3ecc8ee90f0eca7d5ee3eeaeda11433973747d5bf41a3bc93904c7152a5` | Structured validation failed |
| `expr-20261215-001930-5673378-QA_P0008-prompt_json` | `sha256:8c0dcb9d823b1a2ebd0b3f4377aa2722b2ae77015239f20da0d9c960c3773ab0` | Completed |
| `expr-20261215-001930-5673378-QA_P0010-prompt_json` | `sha256:3fda1732b349f37762eecfe607c47b424a33a7ee7654e956215779ee4511e741` | Guard failed on backend HTTP 500 |
| `expr-20261215-002544-3474885-QA_P0010-prompt_json` | `sha256:2c49ae38845574f7866b0fcc548a9102b46a9953a9eaf55a7e66f3c6e09712c0` | Completed retry |
| `expr-20261215-002635-0328291-QA_P0010-prompt_json` | `sha256:02a248c03e009994320e3e886725928f1ac0b05bcf800eccf91418d25c198424` | Completed repeat trial |
| `expr-20261215-002635-0328291-QA_P0015-prompt_json` | `sha256:133ac2b02ee6e0dc007258e826b772cb85afb1a1029bbcd96341465cbed51d91` | Completed with abstention, targeted syntax criterion failed |
| `expr-20261215-004426-7830598-QA_P0016-prompt_json` | `sha256:f70260137885b65ea2901728e6b4bcd153d83b1450049861011bf64561009a3d` | Completed, technical roster gate passed |
| `20261215-010448-1386537-qwen-v2-roster` | `sha256:c3baacac563f87bfc43dd0f63a37a82e126109ff45f4dcccb763110f598decc6` | Completed |
| `20261215-010448-1386537-gemma-v2-roster` | `sha256:f73db29941aefdea0bff830248ac25d0f9c94c4b84853e4d309e8b38e22a01cb` | Completed |
