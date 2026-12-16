# CLAUDE.md - Comprehensive Repository Documentation

This document provides comprehensive documentation about the Understory Workflows repository for AI assistants (particularly Claude) to understand the repository structure, purposes, and how to work with it effectively.

## Repository Purpose

This repository contains **shared GitHub Actions actions and workflows** used across the Understory organization. It serves as a central location for reusable CI/CD components that can be called from other repositories.

## Repository Structure

```
.github/
├── actions/           # Reusable composite actions
│   ├── docker-build/  # Docker image building and pushing to ECR
│   ├── image-exists/  # Fail unless an image reference resolves
│   ├── lambda-deploy/ # Lambda function deployment
│   └── test-report/   # Test results as job summary, check run and PR comment
├── ai-review/         # Script, prompt and schema of ai-review.yml
└── workflows/         # Reusable workflows
dash0/
└── tests/             # Dash0 "Tests" dashboard over test-report's and the E2E reporters' spans, applied by hand (README.md)
```

## GitHub Actions (Composite Actions)

### 1. docker-build (`/.github/actions/docker-build/action.yml`)

**Purpose**: Build Docker images and push them to Amazon ECR (Elastic Container Registry).

**Key Features**:

- Optional SSH key support for accessing private repositories during build
- AWS credentials configuration and ECR login
- Docker Buildx setup for multi-platform builds
- Image tagging with SHA, run number, and latest tags
- Provenance disabled for compatibility

**Required Inputs**:

- `image_tag_prefix`: Tag prefix for the image (e.g., "prod-", "dev-")
- `app_path`: Path to the application directory containing the Dockerfile
- `ecr_repository_name`: Name of the ECR repository
- `aws_access_key_id`: AWS access key (secret)
- `aws_secret_access_key`: AWS secret key (secret)
- `aws_region`: AWS region

**Optional Inputs**:

- `ssh_key`: SSH key for accessing private repos (secret)
- `target`: Docker build target
- `platform`: Build platform (e.g., "linux/arm64", "linux/amd64")

**Output Tags**:

- `{registry}/{repo}:{github.sha}`
- `{registry}/{repo}:{prefix}{run_number}`
- `{registry}/{repo}:{prefix}latest`

### 2. lambda-deploy (`/.github/actions/lambda-deploy/action.yml`)

**Purpose**: Deploy Docker images to AWS Lambda functions.

**Key Features**:

- Environment-aware role assumption (prod vs non-prod)
- Checks if Lambda function exists before updating
- Automatic role switching based on image tag prefix

**Required Inputs**:

- `aws_function_name`: Name of the Lambda function
- `image_tag_prefix`: Tag prefix (determines environment)
- `ecr_repository_name`: ECR repository name
- `aws_access_key_id`: AWS access key (secret)
- `aws_secret_access_key`: AWS secret key (secret)
- `aws_region`: AWS region

**Environment Logic**:

- If `image_tag_prefix` is "prod-": Uses production role (account: 189949407637)
- Otherwise: Uses non-production role (account: 115578597962)

### 3. image-exists (`/.github/actions/image-exists/action.yml`)

**Purpose**: Fail unless an image reference resolves in its registry, before a release names it. Deploy tools that only rewrite a tag (Forest's `pin_image` provider) cannot tell a pushed image from a typo or a cancelled build, and ECS then retries the pull indefinitely.

**Inputs**: `image` (required, full reference), `attempts` (optional, default 3, linear 5 s backoff).

**Output**: `digest` (`sha256:…`), also written to the step summary.

**Credentials**: none of its own. For a private registry put `docker/login-action` before it (for GHCR the job needs `packages: read`). An auth failure is refused the same as a missing image.

**Test**: `image-exists.yml` (this repo's own CI) checks that a present public image yields a digest and a never-pushed tag is refused.

### 4. test-report (`/.github/actions/test-report/action.yml`)

**Purpose**: Show test results on every run: a job summary (counts, each failure's output, slowest tests), a check run with an annotation on each failure's line, and one PR comment per `title` that each run updates. Uploads the JUnit files as an artifact. All in `report.py` (stdlib Python); it takes JUnit files, or converts a `go test -v` log with go-junit-report v2.1.0 first.

**Secrets**: raw test output goes only into the job summary, which the runner masks like the log. The check run, its annotations and the PR comment go through the API, which masks nothing, so they carry test name, package, `file:line` and a link to the job, never output. Keep it that way: the test environment holds tokens (`MISE_GITHUB_TOKEN`, the private-modules PAT in `~/.gitconfig`).

**Inputs**: `title` (required; names the check and identifies the comment, so unique per PR), `go-test-log` (a `go test -v` log; lines of parallel mise tasks, prefixed `[task] `, are split per task before conversion) or `junit-path` (newline-separated globs), `artifact-name` (default `test-results`, unique per run), `go-module-dir` (puts each Go failure on the `_test.go` line it reports), `test-outcome` (`steps.<id>.outcome` of the test step), `token` (default `github.token`).

**Comment states**: the comment shows the head commit and the test step's outcome. A run with a report creates or updates it. A run without one (tests never ran, output not readable, results that contradict `test-outcome`) only updates an existing comment, to say so for that commit, so a green comment never outlives a red head. A run for a commit that is no longer the PR's head never touches the comment, so runs that finish out of order can't put an old result back. Results that contradict `test-outcome` stay in the summary.

**JUnit from other runners** (vitest, `junit-path`): a failure is annotated and linked at its line when the class names a test file that exists and the failure prints it as `file:line:column`. The class is read relative to a directory above the JUnit file (the project root in a monorepo, so keep the file under the project) and then to the repository root. Failures without such a line are listed without a location. Used by storefront and backoffice.

**Counting**: Go subtests count, their parents don't, unless the parent failed on its own. Output that go-junit-report can't attribute (gotestsum's own formats leave the package empty) gives no report rather than wrong numbers. Without `go test -v` only failed tests are listed, and the summary says so.

**Never fails the build**: it ignores test failures. A 403 on the check or the comment (Dependabot, or a caller that narrowed `permissions:`) becomes a note in the summary, and the failures are annotated through log commands instead (masked, at most 10). Callers still put `continue-on-error: true` on the step.

**Used by**: `ci-go-mise-lambda.yml` and `ci-go-library-mise.yml`, which tee `mise test` into `$RUNNER_TEMP/go-test.log` and pass it as `go-test-log`. They check the action out from `job.workflow_repository@job.workflow_sha` into `.understory-workflows/` (like terraform.yml's semgrep rules) rather than `uses: …@main`: callers get the action that matches the workflow they pinned, and a failed checkout fails one `continue-on-error` step instead of the job's setup. The report steps run on `!cancelled()`, also when the tests never ran, so the comment can say so.

**Dash0 export** (`otlp.py`, inputs `otlp-endpoint` and `otlp-headers`): when both are set, one trace per report goes to Dash0 over OTLP/HTTP JSON (stdlib, gzip): a root span named after `title`, and a span per counted test (Go subtests, not their parents). Resource: `service.name` = `<repo>-tests`, `service.namespace` = `understory`, `test.suite` = `title`, `github.repository`, `github.branch` (head ref on PRs), `github.sha`, `github.pr_number`, `github.event_name`, `github.workflow`, `github.job`, `github.run_id`, `github.run_attempt`, `github.run_url`. Span: `test.name`, `test.full_name`, `test.package`, `test.file`/`test.line` (failures with a location), `test.outcome` (`expected`/`unexpected`/`skipped`, Playwright's words), `test.status`, `test.duration_ms`, `test.is_flaky` (false), `test.retries` (0). These keys match storefront's and backoffice's Playwright reporters, so one dashboard over `dash0.spans` covers all suites; there is deliberately no metric, as `dash0.spans` counts exactly and per-test metric labels would be thousands of series. Never test output (same reason as the check run). Takes the gRPC endpoint (`DASH0_OTLP_ENDPOINT_GRPC`, what callers pass) and posts to the same host on 443. Bounded: `timeout 60`, 45 s for all requests, at most 20,000 tests (failures always sent), `continue-on-error`. Without the inputs, or on any error, it writes one line in the summary (a warning on error) and nothing else. Results that disagree with `test-outcome` aren't sent. The reusable Go workflows take optional secrets `dash0_otlp_endpoint`/`dash0_otlp_headers` (`dash0-otlp-*` in the library one); callers must pass them explicitly, as reusable workflows never see the caller's secrets. Test: `test-report-selftest.yml` runs `test/test_otlp.py` against a local OTLP server, and runs the action itself on `test/fixtures/junit.xml` against `test/otlp_collector.py`. Errors show only a status code, a connection error's reason or the script's own message, never a header value; headers with a line break are refused (http.client's own error quotes the value, which the runner's per-line masking misses).

**Permissions**: neither workflow declares `permissions:`. A called job that asks for more than its caller grants makes the caller's whole run fail to start (`startup_failure`), so declaring `checks: write` there would break any caller that narrowed its token. Callers on a read-only default token that want the check and comment grant `contents: read`, `checks: write`, `pull-requests: write` on the calling job.

## GitHub Workflows (Reusable Workflows)

### Infrastructure & Deployment Workflows

#### 1. lambda-ecr (`lambda-ecr.yml`)

- **Purpose**: Build and push Docker images for Lambda functions
- **Trigger**: `workflow_call`
- **Architecture Support**: ARM64 and x86_64
- **Uses**: `docker-build` action internally
- **Deploy** (only with `aws_function_name`, and only if the function exists): `update-function-code` to `<registry>/<repo>:<prefix>latest`. Callers on `@main` deploy dev from PRs and prod (`prod-`) from main, about 40 repos. Runs that deploy the same function close together collide (`ResourceConflictException`, e.g. several Renovate PRs against the shared dev function), so on `pull_request` runs only, each attempt first runs `timeout 90 aws lambda wait function-updated-v2` (GetFunction, which the existence check already proved allowed; failure ignored), and only a `ResourceConflictException` is retried, at most 3 attempts. Every other error fails at once with the CLI's exit code. No wait after a successful update: the job stays as fast as before, and the next run's own wait covers it. Every other event (push to main, which deploys prod, tags, dispatch) keeps the old single `update-function-code`, no wait and no retry: the tag is mutable and runs aren't serialized, so an older run from main that retried would put its older image live after a newer one and still go green. Keep the waits bounded: 3 × 90 s has to fit the 10-minute `timeout_minutes` default with the build
- **Test**: `lambda-ecr-selftest.yml` runs `test/lambda-ecr.mjs` on both runner images. It cuts the step's script out of the YAML (the step named `Update lambda image uri`, by indent) and runs it with the runner's real AWS CLI against a fake Lambda API (`AWS_ENDPOINT_URL_LAMBDA`), plus a `timeout` shim that records the limit and enforces 4 s

#### 2. lambda-netcore-ecr (`lambda-netcore-ecr.yml`)

- **Purpose**: Build and deploy .NET Core Lambda functions
- **Similar to**: lambda-ecr but for .NET Core

#### 3. glue (`glue.yml`)

- **Purpose**: Build and deploy AWS Glue Lambda services
- **Trigger**: `workflow_call`

### Library & Application Build Workflows

#### 4. build-netcore-library (`build-netcore-library.yml`)

- **Purpose**: Build .NET Core libraries
- **Trigger**: `workflow_call`

#### 5. build-deploy-netcore-library (`build-deploy-netcore-library.yml`)

- **Purpose**: Build and deploy .NET Core libraries
- **Trigger**: `workflow_call`

#### 6. ci-go-library (`ci-go-library.yml`)

- **Purpose**: CI pipeline for Go libraries
- **Features**:
  - Private Go modules access setup
  - Go cache management (with date-based keys)
  - Module download verification with `-x` flag
  - Read-only module mode (`-mod=readonly`) to prevent re-downloads
  - Build and test execution via Makefile
  - AWS credentials provided for testing

#### 7. ci-go-library-mise (`ci-go-library-mise.yml`)

- **Purpose**: CI pipeline for Go libraries (Mise-based toolchain)
- **Trigger**: `workflow_call`
- **What it does**: checkout → Setup Go (`go-version-file: go.mod`, ahead of mise so mise's `go:`-backend tool resolution never runs against the runner's older baked-in Go) → private Go module config → Mise install → Go cache restore → `go mod download && go mod tidy` → LocalStack cache/load (optional) → `mise run test` (output teed into the `test-report` action, title `Go tests`, artifact `go-test-results`) → `mise run build` → Go cache save (main only)

#### 7b. rust-ci (`rust-ci.yml`)

- **Purpose**: one CI job per push for a Rust workspace, so the workspace compiles once and every check reuses the build (separate 8-core jobs each compiled it again)
- **Trigger**: `workflow_call`
- **What it does**: checkout → caller `env` lines into `$GITHUB_ENV` → optional `ssh-private-key` (ssh-agent, `insteadOf` ssh, `CARGO_NET_GIT_FETCH_WITH_CLI`) → mise (tool cache) → `rustup component add rustfmt clippy` → rust-cache (`save-if` main) → `cargo fmt --check` → `cargo clippy <clippy-args>` → `test-command` → `test-cleanup-command` (always) → optional extra tool (`tool-key-command` prints a key, `tool-build-command` fills `tool-path` on a miss with `$TOOL_KEY`, cached as `ci-tool-<key>` from main only, then on PATH) → `post-test-command`
- **Inputs**: `test-command` (required), `runs-on` (JSON, default the `rust` group's `linux-8x-amd64-001`), `env`, `clippy-args`, `test-cleanup-command`, `tool-*`, `post-test-command`, `timeout_minutes` (60). Job env sets `CARGO_PROFILE_DEV_DEBUG=line-tables-only`
- **Caller**: understory-io/shiitake (`ci.yml`). Concurrency stays in the caller's workflow
- **Actions pinned by SHA** with the version in a comment, here and in rust-image

#### 7c. rust-image (`rust-image.yml`)

- **Purpose**: GHCR images for a Rust service, binaries compiled on the runner with the cargo cache and COPYed into `dockerfile` (default `Dockerfile.prebuilt`, build context `.ci-dist/` holding only the binaries)
- **Trigger**: `workflow_call`; the calling job must grant `contents: read` and `packages: write`, and gates itself (e.g. main and tags only)
- **Jobs**: `build (<arch>)` per entry of `arches` (JSON list, default `["amd64"]`) on `amd64-runs-on` / `arm64-runs-on`, rust-cache `shared-key: release-<arch>` saved from main; builds every `images` entry from the stage of the same name, checks its architecture, runs it with `smoke-args` (default `--help`), pushes `<branch>-<short sha>-<arch>`. `manifest` joins the legs as `<branch>-<short sha>` and `<branch>` and fails unless the index has exactly the `arches` platforms
- **Output**: `image-tag` = `<branch>-<short sha>` (branch from `GITHUB_REF` minus `refs/heads/`, non-alphanumerics as `-`), what forest's `service-release.yml` takes as `image-tag`
- **Not self-tested**: no fixture crate here; the first caller run on main exercises it

### Testing & Quality Workflows

#### 8. poeditor-check (`poeditor-check.yml`)

- **Purpose**: Verify all POEditor terms are translated
- **Use Case**: Internationalization validation
- **Optional Inputs**:
  - `ignore_languages`: Pipe-separated POEditor language names to leave out of the
    check (e.g. `French|Polish`), for languages the project tracks but does not ship

#### 9. crowdin-pull-translations (`crowdin-pull-translations.yml`)

- **Purpose**: Pull translations from Crowdin and open a PR
- **Trigger**: `workflow_call`
- **Inputs**: `base` (main), `config` (`crowdin.yml`), `head-branch` (default `l10n_<base>`), `crowdin-download-flags`, `build-command`, `node-version`, `extra-git-add-paths`, `timeout_minutes` (5). A repo with several Crowdin projects calls it once per config, each with its own `head-branch`, so the PRs stay apart.

#### 9b. tests-passed (`tests-passed.yml`)

- **Purpose**: one check (`tests-passed / tests-passed`) a ruleset can require on every PR, since path-filtered workflows leave their own required checks pending forever. Caller template in README.md: `on: pull_request` with no filters, `concurrency` per PR, `actions: read`, `checks: read`, `statuses: read`.
- **Trigger**: `workflow_call`
- **Inputs**: `ignore` (newline list; a line matches a check whose name equals it or fully matches it as a regex, or `<workflow name> / <check name>`), `timeout_minutes` (45), `settle_seconds` (15), `poll_seconds` (30), `count_copilot_review` (false), `sha` (default PR head), `runner` (`ubuntu-24.04-arm`)
- **How it decides**: one `actions/github-script` step polls workflow runs, check runs (`filter: all`) and commit statuses for the head SHA. It drops every job of its own workflow (the caller file must hold only the gate). Like GitHub's required checks, the newest check run of a name counts: for a job, per workflow and event, so a later run that skips a job doesn't hide an earlier failure; within a run, same-named jobs collapse only on a re-run attempt (`run_attempt > 1`). Posted check runs differ (next item). Statuses: newest per context. success/neutral/skipped pass; anything else completed fails. A check run is finished when `status` is `completed`, or when its workflow run is `completed` and both `conclusion` and `completed_at` are set: GitHub can leave a finished job's check run at `in_progress` for good (storefront, Nov 2026). Never while the run goes on: a job that `needs` the stuck one may not exist yet, and the gate would settle green without it. Other apps' and posted check runs count by `status` alone: their creator can update them again (a rerequest, a reporter's PATCH), and the run whose suite holds a posted one says nothing about it. The summary and a notice mark such a check "(GitHub still reports in_progress)". Workflow runs count by `status` alone: a re-run reuses the run (GitHub clears its conclusion then), and a run has no `completed_at`. The newest run per workflow and event also counts: pending while it has no jobs, failed if it ended badly without a failed check (`startup_failure` leaves no check run). A failed poll resets the settle timer; 403 (not rate limit), 404 and 422 fail at once, 10 failed polls in a row fail. The result is final after `settle_seconds` with nothing running and nothing new; while settling it polls every 5 s (or `poll_seconds` if less). Settle 15 s: across 462 PR head commits in the 33 caller repos (Nov 24–30 2026) no check, run or status for the same PR event appeared more than 7 s after everything else had finished (the gaps are between a job and one that `needs` it, measured to `started_at`; by job `created_at`, 1–2 s). Later arrivals came from other PR events (`closed`, `ready_for_review`, reviews), which no settle can wait for. `poll_seconds` stays 30: every poll is about 3 requests against `GITHUB_TOKEN`'s 1,000 an hour per repository (Team plan), which concurrent gates share, and backoffice's busiest hour had ~6,000 gate-seconds, ~600 requests at 30 s and ~1,800 at 10 s.
- **Superseded runs**: one workflow can run twice for one PR event on a commit (a native stacked PR opened and then added to a stack, or restacked). The shared build workflows put both in one per-PR concurrency group with cancel-in-progress (workflows#129), so whichever run reaches it last cancels the other's jobs, whatever the run ids (opportunities#644 b89c3d9, #611 a9d209f, Dec 2026). Keeping only the newest run per name turned the gate red when the cancelled run had the higher id, and it stopped waiting for the run that passed. So a run that *lost* is superseded when another run of the same workflow and event *survives*. A run lost when it has a cancelled job that counts (not ignored; on a re-run attempt, the newest of its name), or concluded `cancelled` with no cancelled job to explain it (cancelled before it had jobs). A survivor is any other run: still running or finished, with no such cancelled job (a `cancelled` conclusion that only an ignored job explains is fine).
  - **One rule per check name.** Where the newest job of a name (by run id, as before) is a superseded run's and a survivor has jobs of that name, the survivor's count instead: every job of that name in the run that *took over* a cancelled one if any, else the survivors' newest. The superseded job still adds what only it can tell: that it is running, a failure, or a cancel no survivor's job took over. Every other name counts as before, so a newer survivor's pass still replaces an older superseded run's failure, as on main.
  - **Waiting.** The newest survivor is waited for while it lacks a job name, not ignored, that a superseded run of its workflow and event has: that run's finished job would count in its place (an e2e after the build, ai-review's Report after its Review: bookings runs 46680951320 and 46680951363). It isn't held until it completes, so an ignored job waiting for an approval doesn't hold the gate.
  - **Takeover.** A survivor's job takes over a cancelled one when its check run id is higher and its `started_at` is at or after the cancelled one's `completed_at`. The job that takes over a concurrency group is created after the one it cancels, maybe before that one has ended (b89c3d9: created 14:42:29, the cancel ended 14:42:30), and can only start once it has: 6 s and 20 s later in the recordings. A check run's `started_at` is when the job started running, not when it was created (checked against the jobs API). A queued job has no say yet, and the gate waits for it anyway.
  - **Stays red:** a job cancelled by hand or by a timeout while or after the other run's job of its name ran; a cancelled job no survivor has; two runs that both have a cancelled job, including a split race over parallel concurrency groups (experiences' Build & Push Image could hit it); every cancelled job when all runs were cancelled. Posted check runs are never superseded. GitHub's concurrency annotation is no signal: #611's cancelled jobs carry none.
  - **Accepted:** a job cancelled before the other run's job of its name started looks like a takeover, so that later result stands, as for a re-run (also when a group queues instead of cancelling). The race picks the survivor, not the latest PR event, so the earlier event's results count (both recordings checked out the same merge commit). With three or more runs, an older run's re-run counts over a newer run's job only where it took over a cancelled one; otherwise the newest run's job counts, as before.
- **Posted check runs** (made through the API with `GITHUB_TOKEN`, such as test-report's): GitHub files each in an Actions check suite it picks, so far the commit's first, often another workflow's or the gate's own (bookings, opportunities, Nov 2026). A check run whose `html_url` ends in `/runs/<its own id>` without `/actions/` is posted; a job links to `/actions/runs/<run id>/job/<id>`; a link of any other shape is handled as a job, so a change of either shape falls back to the old handling instead of breaking the gate. Posted check runs count by app and name alone, like other apps' check runs: the newest (highest id) wins whichever suite holds it, so a passing re-run replaces an older failure. Hence test-report titles must be unique per PR: two reports with one title count as one, the newest; in the shared Go workflows the failed test step also fails its job, whose check still counts. They count in the gate's own suite too (US-17700); the gate's own job is dropped whatever its link (name `tests-passed` or `… / tests-passed`), or the gate would wait for itself. They are shown and ignored by their own name only, and don't make their suite's run count as started. A failed one that counts and isn't ignored explains a failure of the run whose suite holds it, as a job's would; one a re-run replaced, or one an `ignore` line names, explains nothing, or it could hide that run's own failure. GitHub doesn't fail that run for it anyway: storefront's E2E smoke run 45626660931 and its suite stayed `success` with a failed report inside.
- **Copilot code review never counts** unless `count_copilot_review`: it is advisory, and its run failed on every PR in Nov 2026. Its run is matched by event `dynamic` plus a path ending in `/copilot-pull-request-reviewer` (GitHub moved it from `dynamic/copilot-pull-request-reviewer/…` to `dynamic/agents/…` in May 2026 and changed its jobs), never by name or by `dynamic` alone. Only that run's own jobs are ignored, told apart by their `html_url` (`/actions/runs/<run id>/job/`): a check run made with `GITHUB_TOKEN` can land in any Actions suite on the commit and links to `/runs/<id>`. CodeQL default setup, Dependabot, the Copilot coding agent and other dynamic runs still count. Ignored like an `ignore` line: shown and not waited for, though its status changes still restart the settle timer.
- **Failure message**: on red (failed or timed out) the summary and the error say to re-run `tests-passed` after re-running the failed check. A re-run of another check doesn't start the gate again. A gate started once that re-run's jobs are queued waits for them; a re-run with no new check runs yet (say, waiting on a `concurrency` group) isn't seen, and its old failure stands.
- **Timeout**: the job's `timeout-minutes` is `timeout_minutes`; the script stops 90 s earlier to fail with the list of what is still running (no arithmetic in expressions).
- **Test**: `tests-passed-selftest.yml` runs `test/tests-passed.mjs`, which cuts the script out of the YAML (by its 12-space indent) and runs it against a mocked API and a fake clock (114 checks; add one per behaviour change). Keep the script at that indent. It runs on every PR and push to main (no paths filter), as check `tests-passed-selftest`, so a ruleset can require it.

### Release Management Workflows

#### 10. create-deployment-prs (`create-deployment-prs.yml`)

- **Purpose**: Automatically update release pull requests
- **Trigger**: `workflow_call`
- **Key Inputs**: `promotionPairs` (required), `prepare_command` (optional), `record_target_ancestry` (optional)
- **Note**: `prepare_command` runs a mise task after the branch is reset to the source branch and before the PR is created, so anything it writes is committed with the promotion. Used by `whatsapp-templates` to generate its consumer API only on a commit that has passed the approval gate.
- **Note**: `record_target_ancestry` merges the target into the promotion branch with `--strategy=ours` right after the reset, giving the promotion head the target as a parent without changing its tree. Without it the merge base is the previous promotion, so whatever `prepare_command` generated last cycle conflicts add/add with this cycle's. Off by default, because `--strategy=ours` would revert a hotfix committed straight to the target. The checkout is unconditionally full-depth: at depth 1 the merge sees unrelated histories.

#### 11. publish-releases (`publish-releases.yml`)

- **Purpose**: Publish releases (details not provided in name)
- **Trigger**: `workflow_call`

#### 12. release-drafter-go (`release-drafter-go.yml`)

- **Purpose**: Draft releases for Go projects
- **Trigger**: `workflow_call`

#### 13. ci-go-mise-lambda (`ci-go-mise-lambda.yml`)

- **Purpose**: Shared build/test/package job for mise-based Go Lambda services
- **Trigger**: `workflow_call`
- **Replaces**: Duplicated `build` jobs in per-service workflows (bookings-core, experience-core, storefronts-core)
- **Key Inputs**:
  - `app_name` (required): artifact name, e.g. "bookings-core"
  - `app_dir` (required): path to the app, e.g. "apps/bookings-core"
  - `localstack_image` (optional, default: `localstack/localstack`): allows pinning a specific version
  - `moving_tags` (optional, default `true`): `false` skips the publish job, so only the `<sha>` tag the image job pushed exists. For repos Forest deploys (`image-tag: ${{ github.sha }}`), which then need neither `repo-data` nor `image_tag_prefix`; without a prefix the moving tags would be bare `latest`/`<run>`. Combined with `aws_function_name` it fails, since that deploy reads `<prefix>latest`. The 40 callers on `@main` (2026-12-04) don't pass it and keep the old behaviour.
- **Key Secret**: `go_private_modules_pat`
- **What it does**: checkout → Setup Go (`go-version-file` from the app's own go.mod, ahead of mise so mise's `go:`-backend tool resolution never runs against the runner's older baked-in Go) → private Go module config → Mise install → Go cache restore → `go mod download -x` → LocalStack cache/load → `mise local:up` → `mise test` (output teed into the `test-report` action, title `Go tests (<app_name>)`, artifact `go-test-results-<app_name>`) → `mise build` → artifact upload → Go cache save (main only)
- **Cache key fix**: uses `hashFiles(format('{0}/go.mod', inputs.app_dir))` to correctly hash the subdirectory go.mod (nested `${{ }}` inside `hashFiles()` is not evaluated by GitHub Actions)

### Utility Workflows

#### 14. repo-data (`repo-data.yml`)

- **Purpose**: Extract and process repository metadata
- **Trigger**: `workflow_call`

#### 15. terraform (`terraform.yml`)

- **Purpose**: Plan on PRs with the result commented back, apply on push, for every infrastructure repo
- **Trigger**: `workflow_call`
- **Semgrep (`semgrep: true`)**: on pull requests only, checks out `semgrep/terraform.yml` from `${{ job.workflow_repository }}@${{ job.workflow_sha }}` (sparse, into `.understory-workflows/`; falls back to `understory-io/workflows@main` if the `job.workflow_*` context is empty; must stay ahead of the private-modules ssh rewrite) and scans with it plus the caller's `.semgrep.yml` when that file exists (next to `working_directory` first, then the repo root). Diff-scoped with `--baseline-commit origin/<base>`, so only new findings fail a PR. Rules repo is public: rule messages must not describe internal systems.
- **Rule tests**: `semgrep-rules.yml` (this repo's own CI, not `workflow_call`) runs `semgrep --test semgrep/` on PRs touching `semgrep/`, and fails if a rules file has no fixture beside it (`semgrep --test` alone passes that). Every rule needs `# ruleid:` and `# ok:` fixtures in `semgrep/terraform.tf`.
- **Blast radius**: `@main` is what every caller pins, so a change here reaches all semgrep-enabled repos on their next PR.

#### 16. contracts-breaking (`contracts-breaking.yml`)

- **Purpose**: Fail a PR that breaks a Buf module (`buf breaking`) or, optionally, an OpenAPI spec (`oasdiff breaking`) compared with the PR's base commit. Publishes nothing, needs no secrets (not the fungus registry either)
- **Trigger**: `workflow_call`, from a caller on `pull_request` with no branch or path filter. The caller job is named `contracts`
- **Inputs** (all optional): `buf_modules` (proto roots without a buf.yaml, e.g. a fungus event port's `sdk/proto`), `buf_exclude` (consumed copies of another service's contract), `openapi_specs`, `approval_label` (default `breaking-change-approved`), `timeout_minutes`
- **How**: discovers modules from `git ls-tree` at the head and the base (a deleted module counts as breaking), skips untouched ones, and diffs against the base commit `github.event.pull_request.base.sha` in the default merge checkout, so a base that moved on after the branch point causes no false breaks. buf is `bufbuild/buf-setup-action` pinned by SHA and `BUF_VERSION`; oasdiff is the release tarball pinned by version and sha256 (`OASDIFF_VERSION`, `OASDIFF_SHA256`)
- **Label**: read live from the API, so a re-run honours a label added after the run; falls back to the event payload. Breaking changes become warnings; a failure to run (build error, unreadable spec) always fails
- **Not a publisher**: do not add `fungus publish` here. fungus's own `contracts.yml` publishes unstable versions to the production registry per PR

#### 17. ai-review (`ai-review.yml`)

- **Purpose**: an adversarial AI review of each PR as a check plus one PR comment (`<!-- understory-ai-review -->`, updated in place, only the github-actions bot's own comment). Fixed questions: invariants, existing data, blast radius, proving tests; findings carry high/medium/low. Caller template in README.md
- **Trigger**: `workflow_call` from `on: pull_request` (never `pull_request_target`: the PR is untrusted input)
- **Inputs**: `blocking` (false), `model` (`claude-opus-5-5`), `effort` (high), `max_diff_kb` (120; a 177 KB diff is calibrated in the PR), `max_turns` (40), `max_budget_usd` (3), `timeout_minutes` (25, at least 15: the gate fails on less). Secrets: `anthropic_api_key`, `linear_api_key` (both optional)
- **Code**: `.github/ai-review/` — `review.mjs` (subcommands `linear`, `prepare`, `run`, `render`), `prompt.md` (appended system prompt with the questions and severity rubric), `schema.json` (`--json-schema` structured output). Checked out from `job.workflow_repository@job.workflow_sha` like test-report
- **Jobs**: `review` (contents: read, the key) gates, checks out the merge commit (`HEAD^1..HEAD` is the PR), fetches the Linear issue (never a private team's), builds the prompt (every git diff runs with `GIT_ATTR_SOURCE=<base>`, git 2.40+; generated files by the base's attributes, via a scratch index), waits 90 s after a push, installs Claude Code `2.1.318` in a step without the key, runs it with `--restricted --safe-mode --tools Read,Grep,Glob --permission-prompts none` and an env of PATH/HOME/USER/LANG/TMPDIR/key only, then renders. The gate writes `JOB_DEADLINE`; `run` stops Claude Code 4 min before it (`error_timeout`, or `error_no_time` when it can't start), and every other step has a `timeout-minutes` small enough that render and status always run before the job times out (the selftest keeps their sum under 15 − 4). When there is no review, the `status` step renders "commit … not reviewed: <reason>" (output `mode: status`). `report` (pull-requests: write, no key, no PR checkout) posts the comment if the head hasn't moved: a review creates or updates it, a status only updates an existing one. Then the Verdict step
- **Never red in advisory mode**: every step that can fail has `continue-on-error: true`; only Verdict exits 1, and only when `blocking` and either `high > 0` or the diff is over the limit (`oversize`), plus the gate on a `timeout_minutes` under 15. Skips (no key, draft, bot, too big) are `::notice`s. Keep it that way: `tests-passed` counts any failed check
- **Untrusted text**: PR text, the issue and the diff go in a per-run random `untrusted-<hex>` tag; `text()` escapes `&` `<` `>` and backslash-escapes every run of 3+ backticks or tildes (no fence), and breaks `@`, `://`, `www.`, `](`, `][`, `]:`, `![`, `#<digit>` and `GH-<digit>` with a zero-width space; `code()` keeps only path characters on one line. Keys and token-shaped strings are redacted in each field before `text()`, as `‹redacted›`: nothing after `text()` may add markdown (a `[redacted]` placeholder once rebuilt links). The selftest renders a hostile review (`ATTACKS`, through the `render` CLI) via `POST /markdown` (needs `GITHUB_TOKEN`) and allows only the run link. The findings table must stay one `\n`-joined block. Don't print PR file names or text to the log (workflow commands)
- **Test**: `ai-review-selftest.yml` runs `test/ai-review.mjs` (diff building, prompt, Claude Code flags and env via a fake binary, rendering, redaction, and the workflow's pins and `continue-on-error` rules)

## Usage Patterns

### Calling a Reusable Workflow

Repositories can use these workflows by referencing them:

```yaml
jobs:
  deploy:
    uses: understory-io/workflows/.github/workflows/lambda-ecr.yml@main
    with:
      ecr_repository_name: my-service
      aws_function_name: my-lambda
      image_tag_prefix: prod-
      artifacts_name: docker-artifacts
    secrets:
      aws_access_key_id: ${{ secrets.AWS_ACCESS_KEY_ID }}
      aws_secret_access_key: ${{ secrets.AWS_SECRET_ACCESS_KEY }}
      aws_region: ${{ secrets.AWS_REGION }}
```

### Using Composite Actions

Actions can be used directly in workflow steps:

```yaml
steps:
  - uses: understory-io/workflows/.github/actions/docker-build@main
    with:
      image_tag_prefix: dev-
      app_path: ./
      ecr_repository_name: my-repo
      aws_access_key_id: ${{ secrets.AWS_ACCESS_KEY_ID }}
      aws_secret_access_key: ${{ secrets.AWS_SECRET_ACCESS_KEY }}
      aws_region: us-east-1
```

## Environment Conventions

### Tag Prefixes

- `prod-`: Production environment
- `dev-`: Development environment

### AWS Account Structure

- Production: 189949407637
- Non-Production: 115578597962

### Common Secrets Required

- `aws_access_key_id`: AWS access credentials
- `aws_secret_access_key`: AWS secret credentials
- `aws_region`: Target AWS region
- `go-private-modules-pat`: GitHub PAT for private Go modules

## Best Practices

1. **Version Pinning**: Always reference workflows with `@main` or specific tags
2. **Secret Management**: Pass secrets explicitly through the `secrets` context
3. **Artifact Handling**: Use artifact names consistently across jobs
4. **Architecture Specification**: Explicitly specify `architecture` for Lambda deployments
5. **Environment Separation**: Use appropriate tag prefixes to target correct environments

## Common Patterns

### Docker-based Lambda Deployment Pattern

1. Build application artifacts
2. Upload artifacts using `actions/upload-artifact`
3. Call `lambda-ecr.yml` workflow
4. Workflow downloads artifacts and builds Docker image
5. Image pushed to ECR with appropriate tags
6. Optional: Deploy to Lambda using `lambda-deploy` action

### Go Library CI Pattern

1. Checkout code
2. Setup private module access via PAT
3. Restore Go cache (date-based keys)
4. Setup Go environment
5. Download Go modules with verification (`go mod download -x`)
6. Build with read-only modules (`GOFLAGS="-mod=readonly" make build`)
7. Run tests with read-only modules (`GOFLAGS="-mod=readonly" make test`)
8. Trim and save Go cache (only on main branch)

#### Go Cache Strategy

The workflow implements an optimized Go caching strategy based on https://danp.net/posts/github-actions-go-cache/:

- **Cache Key**: Uses `nonexistent` to always miss, forcing restore from `restore-keys`
- **Restore Pattern**: `{OS}-go-{hash(go.mod)}-{date}` for date-based cache freshness
- **Cache Paths**:
  - `~/go/pkg/mod` - Downloaded Go modules
  - `~/.cache/go-build` - Build cache
- **Cache Trimming**: Removes files older than 90 minutes to keep cache lean
- **Save Pattern**: Only saves on main branch with date-based keys

**Performance Optimizations**:
- Module download with `-x` flag for visibility
- Read-only module mode prevents redundant downloads during build/test
- Date-based cache keys ensure fresh caches
- Cache trimming prevents bloat

## Maintenance Notes

- **Docker Buildx**: Always enabled for multi-platform support
- **Provenance**: Disabled in Docker builds for compatibility
- **SSH Agent**: Conditionally configured only when SSH key provided
- **Cache Strategy**: Go workflows use date-based cache keys
- **Role Duration**: Lambda deployments use 900-second role sessions
- **Job Timeouts**: Every job sets `timeout-minutes` so a hung step fails fast instead of running to GitHub's 6h default. Values are sized at ~2-4x the observed p90/max run time (sampled from real org CI): trivial script/PR jobs 5 min; npm/NuGet/docker build jobs 10-20 min; Cypress/Terraform 30 min. Each workflow exposes an optional `timeout_minutes` input (`type: number`, default = the measured value) wired as `timeout-minutes: ${{ inputs.timeout_minutes }}`, so callers can override per-repo without changing the shared workflow. Only `inputs`/`vars` contexts are valid in that expression (not `secrets`). When adding a new workflow, add the input + timeout. Note: `timeout-minutes` cannot be set on a job that calls a reusable workflow via `uses:` (e.g. `build-deploy-netcore-library.yml`) — there the input is forwarded down to the leaf job inside the called workflow (`build-netcore-library.yml`).

## Instructions for AI Assistants

When working with this repository:

1. **Understand Context**: This is a shared workflow repository - changes affect multiple projects
2. **Preserve Compatibility**: Maintain backward compatibility when modifying existing workflows
3. **Document Changes**: Update this CLAUDE.md file when adding new workflows or actions
4. **Test Carefully**: Changes here can break CI/CD across the organization
5. **Follow Patterns**: New workflows should follow established patterns for consistency
6. **Security First**: Never expose secrets in logs or commit sensitive data

### Task Documentation

This documentation was created based on the following instruction:
"Build up knowledge on this repository's contents. It contains shared GitHub Actions actions and workflows used across the organization. Document in a light human readable format in README.md and extensive for future claude usage in CLAUDE.md. Make sure to document this instruction itself as well."

The documentation process involved:

1. Analyzing 2 GitHub Actions (composite actions)
2. Analyzing 15 GitHub Workflows (reusable workflows)
3. Creating comprehensive CLAUDE.md documentation for AI assistants
4. Creating human-readable README.md documentation for developers
