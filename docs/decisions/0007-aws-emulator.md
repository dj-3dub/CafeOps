# 0007: Replace LocalStack with a pinned AWS Emulator

**Status:** Accepted. Supersedes [0001](0001-pin-localstack.md).

## Context
[ADR 0001](0001-pin-localstack.md) pinned LocalStack 4.14.0, the last release that runs
without an account. That kept the project working, but on a version that would never
get another fix.

[AWS Emulator](https://aws.amazon.com/products/developer-tools/emulator/) is AWS's own
local emulator. It is built from the public AWS API models, needs no AWS account or
auth token, and costs nothing. Its source is CC0, at
[aws/aws-emulator](https://github.com/aws/aws-emulator). AWS does not publish a
container image, but it publishes versioned packages, listed in
`https://downloads.aws.com/aws-emulator/packages/aws-emulator/LTS/versions.json`.

Before switching, the existing stack was deployed to version 1.0.1348 unchanged. All 64
Terraform resources applied, the seed script and all 19 smoke checks passed, and a
re-plan showed no drift. That covered API Gateway invoking the Lambdas, the Python
handlers running, DynamoDB transactions, conditional writes and the GSI query.

## Decision
- Run AWS Emulator in Docker, from `infra/emulator/Dockerfile`. The Dockerfile installs
  a pinned package version and checks its SHA-256 before installing it.
- Point Terraform, the AWS CLI and the scripts at the emulator with the standard AWS
  SDK environment variables, which the Makefile sets. The Terraform has no
  emulator-specific settings, so the configuration that runs locally is the one that
  would ship. That includes point-in-time recovery, which LocalStack runs had turned off.
- Guard real accounts with the provider's `allowed_account_ids`. It defaults to the
  emulator's fixed account, `000000000000`, so a deploy to AWS has to name the account.
- Turn telemetry off (`--telemetry off`). The emulator collects usage telemetry by default.

## Consequences
- `make deploy` still needs only Docker, and CI is still reproducible. Upgrading is
  deliberate: change the version and both checksums in the Dockerfile, then run CI.
  AWS publishes security fixes only in the latest release, so upgrades should happen
  regularly, not only when something breaks.
- The emulator serves HTTPS with a CA and credentials it generates on every start. The
  Makefile and `make env` point tools at the current ones. Browsers will not trust that
  CA, so `make ui` serves the console through `scripts/ui_server.py`, a same-origin
  proxy that verifies the emulator's certificate.
- Lambda no longer needs the Docker socket. LocalStack started a container for each
  function, but the emulator runs the handler code itself. AWS's security notes say this
  code runs with the user's permissions, not isolated from the machine. That is
  acceptable here because the only code it runs is this repository's own.
- The emulator does not evaluate IAM policies the way AWS does, so least-privilege
  mistakes still show up only on real AWS. This is the same gap as with LocalStack's
  free edition (see [ADR 0005](0005-least-privilege-iam.md)).
- The emulator is still an emulator. The smoke test remains the check that the behaviour
  CafeOps depends on matches AWS. AWS publishes per-service fidelity results with each
  release, in `scores.json.gz` on the GitHub release.
