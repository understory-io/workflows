---
type: Decision
title: Verify private Forest dev from a protected GitHub job
description: Check private DNS, TLS, native gRPC and OCI without a Forest credential or deployment.
resource: https://github.com/understory-io/workflows/blob/main/.github/workflows/forest-dev-tailnet-canary.yml
tags: [forest, ci, tailscale]
status: draft
generated: { by: omp/openai-codex/gpt-6.2-sol, at: "2026-12-15T10:40:00Z" }
---

# Verify private Forest dev from a protected GitHub job

A VPN client is not authorization. A dedicated Tailscale federated identity checks the caller repo, protected environment and exact workflow revision before issuing an ephemeral enrollment key. This workflow checks the approved dev ingress only. It never uses a Forest token and does not check out code or trigger a release. Do not reuse the identity for ordinary PR builds or for production.

## Run the canary

After the isolated tailnet and Platform dev ingress are approved, create and protect `forest-dev-ci` in the private caller repo `understory-io/forest-ci-canary`. The reusable job names that environment; the caller's `uses:` job does not. Pin the reusable workflow to the full commit SHA accepted by federation, and grant the caller job only `id-token: write`. Set **caller repository variables** `TS_FOREST_DEV_CI_CLIENT_ID`, `TS_FOREST_DEV_CI_AUDIENCE`, and `FOREST_DEV_CI_INGRESS_CIDRS` (two dedicated `/27`s from the approved Platform output, comma-separated without spaces). These are not credentials; environment review and federation enforce admission. Do not use `secrets: inherit`.

Dispatch from protected `main`. Require a native health RPC reporting `grpc-status: 0` and OCI HTTP 200 through the private ingress, then correlate with ALB telemetry. The health probe checks protocol reachability, not the protobuf `SERVING` response or application readiness. Separately verify wrong workflow/ref identities fail exchange and the admitted identity cannot reach state, prod or the UI. No registry artifact availability, publish permission or annotation behavior is implied.
