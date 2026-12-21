# Architecture Decision Records

Short records of the decisions that shaped CafeOps: the context, what was decided,
and what it costs. Each one answers "why is it built this way?"

| # | Decision |
|---|----------|
| [0001](0001-pin-localstack.md) | Pin LocalStack to 4.14.0 (superseded by 0007) |
| [0002](0002-table-per-entity.md) | One DynamoDB table per entity, not single-table design |
| [0003](0003-transactions-and-stock-ledger.md) | DynamoDB transactions and an append-only stock ledger |
| [0004](0004-function-per-resource.md) | One Lambda per resource, routing inside the function |
| [0005](0005-least-privilege-iam.md) | One least-privilege IAM role per function |
| [0006](0006-rest-api-gateway.md) | API Gateway REST API rather than HTTP API |
| [0007](0007-aws-emulator.md) | Replace LocalStack with a pinned AWS Emulator |
