# 0005: One least-privilege IAM role per function

**Status:** Accepted

## Context
The first version gave one shared role `dynamodb:*`, `logs:*` and `cloudwatch:*` on
`*`. Any function could delete any table in the account.

## Decision
Each function gets its own role. Its policy is generated from the `permissions` list in
`infra/terraform/lambda.tf`: specific actions on specific table ARNs (and the GSI ARN
for the one `Query`), plus `logs:CreateLogStream` / `logs:PutLogEvents` on its own
log group only.

| Function | Items | Orders | StockMovements |
|---|---|---|---|
| items | Scan, GetItem, PutItem, UpdateItem, DeleteItem | none | PutItem |
| orders | BatchGetItem, UpdateItem | Scan, GetItem, PutItem, UpdateItem | PutItem |
| stock | GetItem, UpdateItem | none | PutItem, Query (index) |

## Consequences
- A bug or compromise in one function is limited to what that function legitimately needs.
  For example, `stock` cannot read orders and nothing can delete a table.
- The permission list must change when code starts using a new action. AWS Emulator does
  not evaluate IAM policies the way AWS does, and never denies a request signed with its
  own key, so a missing permission would first show up on real AWS. This is a known gap
  in local testing (see [ADR 0007](0007-aws-emulator.md)).
