---
type: Decision
title: Keep HCP Terraform CI plan-only after the December breach
status: temporary
resource: https://github.com/understory-io/workflows/blob/main/.github/workflows/terraform.yml
tags: [decision, terraform, incident-response]
---

# Context

After the December 9 HCP Terraform breach, treat Terraform Cloud state and credentials as potentially exposed. Kasper paused applies through HCP Terraform, not pull request review or Forest deployments.

# Decision

The shared HCP Terraform workflow runs only on pull requests and cannot apply. Keep standalone Terraform Cloud CI workflows plan-only as well. This does not disable HCP Terraform VCS-triggered runs, already queued runs, or reruns pinned to old workflow revisions. Plans still depend on HCP Terraform being available and safe to use.

# How to revert

Only after Kasper lifts the pause, review HCP Terraform VCS settings and outstanding runs with the workspace owners. To restore GitHub Actions applies, revert the shared workflow change; all callers on `@main` pick it up together. Revert each standalone plan-only change separately on its target branch only if that workspace and its credentials are cleared for applies. The revert merge itself can trigger an apply, so review the target revision and plan before merging.
