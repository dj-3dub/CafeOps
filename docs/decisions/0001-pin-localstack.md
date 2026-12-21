# 0001: Pin LocalStack to 4.14.0

**Status:** Superseded by [0007](0007-aws-emulator.md)

## Context
The project originally used `localstack/localstack:latest`. LocalStack releases after
4.14 (the 2026.x calendar-versioned images) refuse to start without a
`LOCALSTACK_AUTH_TOKEN`, so a fresh clone stopped working with no change to this repo.
That is exactly the failure an unpinned dependency invites.

## Decision
Pin `localstack/localstack:4.14.0`, the last release that runs without an account.
The Terraform providers are pinned the same way, and `.terraform.lock.hcl` is committed.

## Consequences
- `make deploy` works for anyone with Docker, with no sign-up, and CI is reproducible.
- The project will not get LocalStack fixes automatically. Upgrading is a deliberate
  change: get an auth token, bump the tag, run CI.
- LocalStack is an emulator. Behaviour the project depends on (transactions, conditional
  writes, GSI queries) is covered by the end-to-end smoke test, so a difference between
  LocalStack and AWS would show up there first.
