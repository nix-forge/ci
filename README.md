# nix-forge CI

[![OpenSSF Baseline](https://www.bestpractices.dev/projects/14642/baseline)](https://www.bestpractices.dev/en/projects/14642/baseline-2)
[![OpenSSF Developer Best Practices](https://www.bestpractices.dev/projects/14642/badge)](https://www.bestpractices.dev/en/projects/14642/passing)
[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/nix-forge/ci/badge)](https://scorecard.dev/viewer/?uri=github.com/nix-forge/ci)

Shared workflows and small actions for nix-forge repositories. Package and
platform build definitions remain in their source repositories.

For tagged source archives, see [release provenance and verification](docs/slsa.md).

[Read the workflow architecture and migration guide](https://nix-forge.github.io/ci/).

## Shared workflows

| Workflow | Caller permissions | Contract |
| --- | --- | --- |
| `flake-lock.yml` | `contents: read` | Required `lockfile` input; fails on missing or unhealthy lockfiles |
| `codeql.yml` | `contents: read`, `security-events: write` | `languages` input; analysis using build-mode none |
| `dependency-review.yml` | `contents: read` | Fail on new vulnerabilities at low severity or higher; optional `base-ref` and `head-ref` for dispatch |
| `request-review.yml` | `pull-requests: write` | Metadata-only `pull_request_target`; human PRs excluding the maintainer |
| `nur.yml` | `contents: read` | Caller supplies `scripts/check-nur.py` and `tests/nur-supported.nix` |
| `retry-scorecard.yml` | `actions: write`, `contents: read` | Retry current default-branch Scorecard GitHub API 502/503/504 failures; at most two retries |

Call reusable workflows at the job level using a full commit SHA. Callers retain
events, concurrency and repository-specific inputs. Permissions cannot increase
inside a called workflow. No shared workflow inherits all caller secrets.

```yaml
jobs:
  lock:
    permissions:
      contents: read
    uses: nix-forge/ci/.github/workflows/flake-lock.yml@RELEASE_COMMIT_SHA
    with:
      lockfile: flake.lock
```

Replace `RELEASE_COMMIT_SHA` with the full commit listed in a tested release.
CodeQL builds requiring custom commands, such as Swift, stay in the caller.
Scorecard publication also stays local because its publishing API restricts the
workflow's steps and OIDC context.

## Actions

`actions/fuzz-atheris` runs a bounded Atheris campaign against an existing
`fuzz/*.py` file in the checked-out caller. The caller retains its event triggers,
required job name, checkout, permissions, runner, and any target-specific setup
such as Nix. The action pins Python setup and Atheris, rejects paths outside the
top-level `fuzz/` directory, limits the campaign to 600 seconds and each input to
120 seconds, and uploads crashing inputs for seven days on failure. Its defaults
are Python 3.12, a 180-second campaign, and a 10-second input timeout. Repositories
that use Python 3.14 or invoke Nix during fuzzing set `python-version: '3.14'` or
`input-timeout: '60'` respectively. Call the action at a full tested commit SHA:

```yaml
- uses: nix-forge/ci/actions/fuzz-atheris@RELEASE_COMMIT_SHA
  with:
    target: fuzz/target_fuzzer.py
```

`actions/repository-checks` materializes the caller's partitions, then enters its
Nix shell once to run hooks and publication checks. Check out full history with
`fetch-depth: 0`. The default scan checks HEAD history and an archive of the complete
committed tree. An optional historical baseline never suppresses current-tree
findings. Repositories can supply a publication script for stricter local policy.
These are read-only build steps; do not use them in privileged metadata jobs.
The optional `dev-shell` input selects a repository shell and defaults to
`default`. A dedicated hook shell can avoid building product binaries or pulling
interactive development tools into lint jobs. Keep native product validation in
the repository's build and integration jobs.

`actions/validate-workflows` runs the library's pinned actionlint, Zizmor,
Yamllint and consumer contract validator against the caller's workflows, composite
actions and onboarding templates. It rejects mutable external references, mixed
shared releases, persisted checkout credentials, shallow history scans, missing
queue triggers and callbacks, missing timeouts, broad default permissions and
incomplete template metadata. Set up Nix before calling either action.

Validation includes both `action.yml` and `action.yaml` beneath `actions/` and
`.github/actions/`. Repositories containing only composite actions run the
applicable action checks without invoking the workflow-only linter.

`actions/setup-nix` installs the tested Determinate Nix version. It downloads the
installer release named in `actions/setup-nix/nix-installer.sha256` and runs it
only if its SHA-256 matches that file. A mismatch stops the job before Nix is
installed. Supported runners are x86_64 and aarch64 Linux and aarch64 macOS.

Store caching remains disabled by default. With `cache: 'true'`,
`cache-write-mode: read-only` restores without saving. The compatible default `auto` retains writes only for
trusted default-branch pushes/dispatches; explicit `seed` also permits a scheduled
default-branch producer and rejects an untrusted event/ref. No input can authorize
PR or merge-group writes. A seed and its consumers must share `cache-scope` and
optional `cache-partition`; distinguish native shards, guide and static workloads.
Keys use actual installed Nix runtime identity, OS/architecture, workload, relevant
lockfiles and source revision. `cache-lockfiles` defaults to `**/flake.lock`.
Optional `cache-restore-compatible: 'true'` permits an older lock's store within
the same runtime/platform/workload; Nix still requires exact output identity.
These v2 keys deliberately invalidate the earlier fixed-version namespace.

Setup reports only effective provider origins and public-key names, never URL
authentication, query strings or access tokens. Outputs expose exact/restored keys,
primary/prefix hits and write eligibility. Restore/policy time appears in the job
summary; actual save/transfer results remain in the cache action's post-job log.
The shared action never enables purge permissions and retains the 2 GiB GC target;
live roots can exceed it. Retain intended `--no-link` outputs with the flake action's
`cache-roots` input or explicit Nix out-links before post-job GC. Measure useful
retained paths, archive size and end-to-end transfer cost rather than assuming
this target is a hard quota or that eligibility proves a successful upload.

This action archives the Nix store. Enable it only for workloads whose entire
store can be shared with contributors. Fork pull requests can read base-branch
caches ([GitHub cache access rules](https://docs.github.com/en/actions/reference/workflows-and-actions/dependency-caching#restrictions-for-accessing-a-cache)).
Nix's `allowSubstitutes = false` controls substitution; it does not exclude a path
from this archive. Keep jobs producing secrets or redistribution-restricted
outputs uncached.

`actions/reconcile-queue` executes the packaged script from this repository,
without checking out caller code. Supply the JSON `workflows` list and optional
`source-run-id`; the workflow grants checks read and actions, contents,
pull-requests and statuses write. It preserves commit/run-attempt checks and never
mirrors skipped validation as success. `actions/queue-completion` notifies this
trusted reconciler from dispatched queue runs. Retain the caller's existing
`Queue completion callback` name and event guard.

List every workflow that reports a required check in `workflows`, and give each a
`workflow_dispatch` trigger. GitHub starts no workflows for a queue entry of
`github-actions[bot]`, so a check of an unlisted workflow never reports and the
entry blocks the queue until it times out. The reconciler looks for this mistake
twice and names the check in an `::error::` annotation. It does not admit a bot PR
while a required check on its head comes only from unlisted workflows. The same
head enters after the list is corrected. It also compares a completely validated
queue commit with the checks that classic protection and rulesets bind to GitHub
Actions, which covers later requirement changes and jobs that skip on dispatch.
Checks of other apps are not compared. The existing permissions suffice; when a
read fails, the log says so and reconciliation continues as before.

Package-source callers can also notify the reconciler when validation starts and
finishes. Add optional `source_run_attempt` and `source_activity` dispatch inputs
to the default-branch reconciler, forwarding them to `source-run-attempt` and
`source-activity` on `actions/reconcile-queue`. Source callback jobs use
`actions/queue-completion` with `source-activity: in_progress` at start and
`source-activity: completed` after all validation jobs. Restrict these jobs to
same-repository dispatched `automation/package-updates-` branches and retain
only their existing `actions: write` permission. Queue callbacks can omit the
new input and keep their original payload.

The reconciler validates the producer run's repository, workflow identity,
path, branch, head and attempt before using its metadata. Start notifications
invalidate previous mirrored jobs and admission without waiting for builds;
completion notifications wait briefly for their own producer to finish and
revalidate its actual attempt. A delayed start for a completed attempt reads
the completed results. Verified obsolete attempts or advanced/deleted producer
branches stop without any status or queue writes; tampered identities and future
attempts remain errors. An already queued source PR cannot bypass this check.
Statuses never replace the required native jobs or relax branch protection.
After publishing new complete queue success, reconciliation waits at most 55
seconds for GitHub's asynchronous merge to expose a different live front ref.
It verifies that ref and dispatches its missing validation through the existing
handler once. An empty queue returns immediately without a warning. Running or
failed candidates do not start this additional poll;
there is no recursive recovery dispatch.

The actions read the default branch from GitHub's repository event metadata.
Use that same default branch in the caller's callback guard. A package updater
can opt in to admission with `automation-branch`; it accepts only that exact
branch from the same repository and the `github-actions[bot]` author. Dependabot
admission remains enabled. Same-repository Dependabot updates to existing action
SHA pins can enter automatically after full immutable workflow blobs prove that
only pins and version comments changed. Runtime code, permissions, renamed or
new workflows, and other automation changes still require deliberate admission.
A package repository can opt in to dispatched source-PR result reporting with
`package-source-checks`, a JSON object mapping each configured workflow filename
to its required job names. Include every protected context exactly once and
include `dco.yml` with `DCO sign-off`. Keep this map aligned with branch protection.
The source adapter accepts only open, non-draft, same-repository PRs from the
GitHub Actions bot on `automation/package-updates-<package>` branches. It proves
one actual parent on protected default-branch history, changes limited to the
selected `pkgs/by-name/<prefix>/<package>/` directory and `docs/catalog.md`, and
workflow blobs identical to current protected main. It executes no PR code.

Source statuses link actual successful required jobs only after every configured
workflow and required job passes on the exact source SHA. A blocked approval run
can be ignored only when its jobs endpoint proves zero jobs. Failed, pending,
skipped, missing, stale and untrusted evidence never becomes success; newer
attempts invalidate older source adapter results. Actual failed required jobs
receive failure statuses linking the current failed job. Normal required checks
and expected-head merge-queue admission still apply. Unchanged completed runs reuse
only this bot's previously verified job attestations for the same run and attempt;
latest-run metadata remains live. Immutable Git objects and workflow identity are
cached only within one reconciliation. Opted-in callers should also reconcile
`workflow_run` requested and in-progress events to invalidate rerun results early.
These events inspect only their exact source head; initial events without prior
results do not poll validation, and unrelated scans skip already-admitted heads.
Keep hourly scheduled recovery for missed events. This opt-in adds no token
permissions and leaves existing synthetic queue result reporting unchanged.

Set `base-sha-workflows: '["ci.yml"]'` for a workflow that declares a `base_sha`
dispatch input. This supplies the queue commit's first parent for derivation
comparison without teaching the shared library repository names.

Reconcile after pull-request and merge-group validation completes. Dispatched
queue validation uses its completion callback. Push scans and scheduled security
scans do not need another reconciliation job. Keep hourly scheduled recovery for
delayed queue refs or missed callbacks. Reducing the previous three hourly polls
to one saves 48 scheduled runs per repository per day, while normal queue
progress remains event-driven. A missed callback can wait until the next hourly
run, and GitHub can delay scheduled jobs further.

After observing a queued bot PR, reconciliation waits up to 55 seconds for the
live front entry's validation ref. GitHub can acknowledge admission before that
ref exists; old refs do not satisfy readiness for a different queued commit.
Empty queues do not wait. Keep scheduled reconciliation as a backup for longer
GitHub delays; exhaustion emits a warning and never invents passing checks.

Completed failures, timeouts and cancellations from the latest dispatch attempt
are reported as failures, so they release the queue instead of blocking later
PRs until timeout. Other workflows need not finish before reporting a verified
failure. Passing results still require the complete configured workflow set to
succeed. Missing, skipped and stale evidence never becomes a pass.

The queue fallback remains necessary with current `GITHUB_TOKEN` admission.
Replacing it requires an installed GitHub App and proof that app-authenticated
admission produces native merge-group checks. No app key is required for this
release. Do not provide privileged tokens to PR build steps.

## Discovered inputs

`actions/discover-lockfiles` emits a JSON `lockfiles` output for a workflow matrix.
It requires a tracked `flake.lock` for each tracked `flake.nix` in the caller
repository. Deleting only the lockfile fails discovery; deleting the entire
partition removes its matrix entry. Added, renamed and deleted partitions change
that inventory without edits to the workflow. Submodules own their lockfile
health jobs.
Require a stable aggregate job that waits for the complete matrix and fails for
any failed, cancelled or skipped matrix. Protect that aggregate instead of
individual lockfile names, so adding coverage cannot be bypassed and deleting a
partition does not leave an obsolete required status. Migrate existing branch
rules only after the aggregate has passed on PR and merge-group runs.

`actions/materialize-partitions` discovers nested flakes across the checkout and
initialized submodules. `actions/repository-checks` now uses this discovery by
default. Its `partitions` input still accepts explicit newline-separated paths
when a repository needs a different boundary.

`actions/flake-checks` takes a native `system` and builds every name in
`checks.<system>`. Each check gets a separate Nix evaluation with one evaluator
thread and one build job. Build cores default to two and can be configured.
A caller whose complete native check set exceeds one runner's practical time
limit can run deterministic, disjoint subsets in parallel. Give each matrix job
the same `partition-count` and a distinct zero-based `partition-index`; sorted
check names are assigned round-robin, and an empty partition fails instead of
silently dropping coverage.
When check costs differ substantially, a caller can pass a `weights-file` path
to a JSON file with a positive `default` number and optional `weights` mapping
from check names to positive relative costs. The action then assigns heavier
checks first to the least-loaded partition. The weights stay with the caller so
its CI can tune them without changing the shared action.
A failed check does not suppress later checks; the action fails if any fail.
Failed, malformed or empty discovery cannot accidentally build a default package
or report success. Register platform availability in the flake that owns the
check, rather than maintaining a second CI allowlist. This follows the
[Nix checks contract](https://nix.dev/manual/nix/stable/command-ref/new-cli/nix3-flake-check).

On pull requests and merge groups, `actions/flake-checks` compares every current
check derivation with the event's base commit. The action performs a bounded
fetch when a shallow checkout does not contain that commit and marks its local
Git flake URL as shallow for Nix evaluation. It skips a build only
when both derivation paths are identical **and** configured owning GitHub Actions
checks succeeded on that exact base. Set `base-success-checks` to a JSON array
of the caller's required aggregate names and grant that job `checks: read`.
Only the latest exact-head, successful, completed GitHub Actions checks count;
failed, skipped, pending, missing, malformed or unavailable evidence rebuilds.
The default empty list realizes current checks rather than trusting an arbitrary
manual base. Syntax compatibility is retained, but callers must configure this
evidence to opt into base-result reuse. New checks, changed checks, unavailable
history, and base evaluation failures retain the conservative full-build
behavior. The optional `base-revision` input overrides event discovery for manual
dispatches. Each base check evaluation has a 60-second limit by default; a
timeout builds the current check instead of waiting on historical evaluation.
Set `base-eval-timeout` to zero only when complete comparison is worth an
unbounded wait.

`eval-batch-size` is opt-in (default 1, maximum 8). Small selected batches reuse
one evaluator for current paths and one for base paths. Missing/throwing base
members rebuild; a historical batch failure or timeout rebuilds its current
members without per-member historical retries. Current batch failures fall back
to the original isolated current evaluations, retaining per-check failure reports.
The configured base timeout applies once per batch. Arbitrary Unicode attribute
names retain JSON-decoded lookup; unselected checks are not forced.

By default the action builds one check at a time. Set `max-jobs` to a number or
`auto` to build all changed checks in one parallel Nix invocation after the
comparison. Checks that share dependencies then finish about as fast as with
`nix flake check`. One failure does not stop the others, and the action names each
check that has no result. This is a replacement for a full `nix flake check`:

```yaml
permissions:
  checks: read
  contents: read
steps:
  - uses: actions/checkout@<commit>
  - uses: nix-forge/ci/actions/setup-nix@<commit>
  - run: nix flake check --no-build
  - uses: nix-forge/ci/actions/flake-checks@<commit>
    with:
      system: ${{ matrix.system }}
      base-success-checks: '["check (${{ matrix.system }})"]'
      eval-batch-size: '8'
      max-jobs: auto
      cores: '0'
```

`nix flake check --no-build` still evaluates the packages, modules and shells,
which are not part of `checks`. It cannot write to the store, so an interpolated
source such as `"${pkgs.path}/file"` fails on a new runner; use
`pkgs.path + "/file"`. The job summary lists the reused, built and failed checks.

`cache-roots` accepts an absolute job-owned directory. Successful builds use
hashed-name out-links there instead of `--no-link`, retaining all their outputs
through post-job cache GC. This is artifact retention, not a substitute for a
required native host runtime proof. Keep roots alive until the cache post-action
finishes; do not reuse the directory across unrelated job owners.


Workflow syntax and policy validation share one inventory, including nested
composite actions using either `.yml` or `.yaml`. Explicit supported runner maps,
security expectations, action commit pins and deployment policy remain deliberate
configuration. Discovery does not change repository permissions or merge rules.

## Development and releases

```sh
nix flake check
nix run .#validate-workflows -- /path/to/consumer
nix develop --command bash scripts/check.sh
```

`validate-workflows` packages the workflow validators, policy file and Python
contract checker together. It accepts the consumer repository directory and
supplies its own tool PATH. The composite action invokes this same package.
`checks.validation` also runs shell lint, Python lint and the regression suite
inside the Nix build sandbox. The privileged queue actions retain their
API-only execution model and do not enter a Nix environment.

Validation covers actionlint, pedantic Zizmor, YAML, Ruff and the consolidated
queue regression cases. Consumer CI must also pass on PR, merge-group and manual
dispatch events. A called workflow can change check names; inspect GitHub's actual
checks and update required-check configuration together with each migration.

Publish semver releases after validation. Consumers pin the release commit and
Dependabot proposes updates. Shared privileged-automation changes require review
even when labelled as patch updates. Roll back a consumer by restoring its prior
SHA. Action pins do not automatically pin every downloaded runtime dependency.

The source is MIT licensed. Third-party actions and Nix packages retain their own
licenses. The library neither builds the nix-conf desktop closure on hosted
runners nor publishes package outputs to an external binary cache.

## Version 2 migration

Version 2 removes `automerge.yml`. Remove its consumer wrapper and its name from
reconciler workflow-run triggers. The existing reconciler owns automatic admission
after required checks pass. It requires human admission for `.github/`, `actions/`,
`scripts/` and `workflow-templates/` changes, including rename source paths. This
leaves one admission policy and avoids a redundant privileged workflow per bot PR.
Existing immutable version 1 references still resolve to their original contents.

Update every shared reference in one consumer to the same tested release commit.
Composite actions preserve existing required job names. Preserve specialized
builds and Scorecard publication, and validate both PR and merge-group events.
See [the research and measurements](docs/architecture.md) for the decisions and
limits of the performance evidence.

Use the release-sync command to prepare a rollout across local checkouts:

```sh
python3 scripts/sync-release.py --check /path/to/consumer /path/to/community
python3 scripts/sync-release.py /path/to/consumer /path/to/community
```

It resolves GitHub's latest published stable release to a commit SHA and updates
workflows, nested composite actions and onboarding templates together. `--check`
reports drift without writing and exits nonzero when updates are needed. Use
`--release v2.4.0` for a deliberate rollback to that published release. The command
does not commit, push or merge. Validate each changed checkout before publication.
Keep `nix-forge/ci` in its own Dependabot group so unrelated action updates do not
make the shared release diff harder to review.

Dependabot scans both root workflows and `/actions/*`, grouping each action
across directories. Without the explicit composite-action directories, the root
configuration misses their nested third-party pins. New composite actions are
covered by the glob. See the
[Dependabot directory and grouping reference](https://docs.github.com/en/code-security/reference/supply-chain-security/dependabot-options-reference#directories-or-directory).

Repositories with host-only deployment checks can expose a separate, system-indexed
CI output and pass `checks-output: ciChecks`. Derive that output from the ordinary
checks and the deployment component's own check inventory. Keep the host-only
checks available through `checks` and the existing deployment commands. Missing
or empty CI outputs fail discovery, and every selected check still must pass.
