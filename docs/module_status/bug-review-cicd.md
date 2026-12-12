# Module status: bug review, code review, CI/CD

Branch `agent/bug-review-cicd`, base `devpilot-redesign` a9f3e75.

## Real and tested

| Capability | Code | Evidence |
|---|---|---|
| Static rules: yaml.load without SafeLoader, pickle, shell=True, os.system, eval/exec, SQL f-string, verify=False, extractall, autoescape=False, innerHTML, child_process exec, JS eval, bare except, swallowed exception, mutable default, requests without timeout | `backend/analysis/rules.py`, `backend/analysis/scanner.py` | `tests/unit/test_analysis_scanner.py` runs on `tests/fixtures/analysis_repo/app/settings.py`. Planted issues are located by marker comment; clean controls must not fire. |
| Secret detection (reuses `backend/core/secrets_scan.py`), redacted in every snippet | `scanner.py` `_secret_findings` | Scanner test asserts the planted key is detected and not shown in the snippet. |
| Streamed repo scan, one SSE `finding` event per finding | `backend/api/analysis.py` `POST /api/v1/analysis/{owner}/{name}/scan` | Live output below. |
| Trace to likely location: frames mapped to repo files, innermost first, code window and rule hits | `backend/analysis/investigate.py` (reuses `backend/services/stacktrace.py`) | `tests/unit/test_analysis_investigate_llm.py` |
| Diff review: comments only on added lines, file-level missing-test note, merge verdict | `backend/analysis/review.py`, `POST /api/v1/analysis/{owner}/{name}/review` (PR, commit or pasted diff) | `tests/unit/test_analysis_review.py` on `tests/fixtures/analysis_repo/planted.diff` |
| Workflow lint: unparsable file, missing permissions and timeout, unpinned or branch-pinned actions, outdated majors (snapshot floors; SHA pins read the `# vN` comment), pull_request_target checking out the PR head, script injection from event text, secret echo, curl piped to shell, missing cache | `backend/analysis/ci_lint.py` | `tests/unit/test_analysis_review.py` (including SHA-pin and repeated-ref regressions); real run on `pallets/flask` below |
| CI metrics: success rate, run duration (approximate), queue time, duration trend, flaky workflows (same commit both outcomes), slowest jobs, MTTR, failure groups (log signature when logs fetched, else job and step), deploy frequency and lead-time proxy when a deploy-like workflow exists | `backend/analysis/ci_metrics.py`, `ci_report.py`, `POST /api/v1/analysis/{owner}/{name}/ci-report` | `tests/unit/test_analysis_ci_metrics.py` (synthetic test data only) |
| LLM review of flagged files, validated: a finding is kept only if its line exists in the file; confidence capped at 0.7; labelled `source=llm` | `backend/analysis/llm_review.py` | `validate()` unit test. The live LLM path is not exercised (no `OPENROUTER_API_KEY` in this environment). |
| Pages: bug_investigation (scan, filter, sort, mark false positive or resolved, JSON and Markdown export, trace tab), code_review (PR URL or number, commit, pasted diff, merge verdict, Markdown export), cicd (metrics, lint, recommendations, no-CI message) | `frontend/pages/*.py`, `frontend/components/analysis_common.py` | Streamlit AppTest as DEVELOPER against the real backend: 0 exceptions on all three pages (see below). |

## Missing or limited (also stated in the UI where it applies)

- Known-vulnerability lookup for dependencies: not implemented. No advisory source is configured. The scan reports this under "Not analysed".
- Selected-file review (as opposed to PR, commit or diff): not implemented.
- Lead time uses run creation to completion for deploy-like runs. Commit time is not fetched, so this is a proxy, labelled as such.
- Run duration is start to last update (`updated_at`), an approximation.
- Flakiness is a signal from same-commit reruns with mixed outcomes, not proof.
- Rules cover Python and JS/TS patterns. Java, Go and others are only covered by the generic secret patterns.
- Private repositories need a connected repository the user can access. Public repositories work without connecting.
- A scan reads at most 300 files (default 150). Larger repos are reported as partially scanned.
- Outdated-action floors are a snapshot in the checker. The lint text says to confirm the current release.
- No database migration was added.

## Commands and results

Results are recorded in the sections below and in the final commit message.
