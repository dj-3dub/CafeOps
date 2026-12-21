# Architecture

## Components

```mermaid
flowchart LR
    client["Web console / curl"] -->|HTTPS| apigw["API Gateway (REST)<br/>stage throttling<br/>CORS preflight (MOCK)"]
    apigw -->|"/items/*"| items["λ cafeops-items"]
    apigw -->|"/orders/*"| orders["λ cafeops-orders"]
    apigw -->|"/stock/*"| stock["λ cafeops-stock"]

    items --> tItems[("Items")]
    items --> tMoves[("StockMovements<br/>GSI sku-ts-index")]
    orders --> tItems
    orders --> tOrders[("Orders")]
    orders --> tMoves
    stock --> tItems
    stock --> tMoves

    items -.-> logs["CloudWatch Logs<br/>one group per function"]
    orders -.-> logs
    stock -.-> logs
```

| Layer | Implementation |
|---|---|
| API | API Gateway REST API, Lambda proxy integration, one `/{resource}` + `/{resource}/{proxy+}` pair per function ([ADR 0006](decisions/0006-rest-api-gateway.md)) |
| Compute | Three Python 3.12 Lambdas with in-function routing ([ADR 0004](decisions/0004-function-per-resource.md)) |
| Data | Three on-demand DynamoDB tables ([ADR 0002](decisions/0002-table-per-entity.md)) |
| Security | One IAM role per function, scoped to its tables and actions ([ADR 0005](decisions/0005-least-privilege-iam.md)) |
| Observability | One JSON log line per request (request id, route, status, latency) in a log group per function with 14-day retention |
| Infrastructure | Terraform, generated with `for_each` from one `functions` map in `infra/terraform/lambda.tf` |
| Local cloud | AWS Emulator 1.0.1348 in Docker, pinned and checksum-verified ([ADR 0007](decisions/0007-aws-emulator.md)) |

## Request lifecycle

Every handler is wrapped by `common.http.api_handler`, so all routes behave the same way:

1. API Gateway matches `/orders` or `/orders/{proxy+}` and invokes `cafeops-orders` with a proxy event.
2. `api_handler` parses the event into a `Request` (method, resource, proxy path, query, body).
   Bodies are parsed with `Decimal` for numbers, so prices never pass through binary floats.
3. The function's `route()` dispatches on method and resource, validates input
   (`common.validation`) and does the work.
4. Errors raised as `ApiError` become JSON responses with a stable error code:

   ```json
   {"error": {"code": "INSUFFICIENT_STOCK", "message": "...", "details": [...]}}
   ```

   | Status | Meaning |
   |---|---|
   | 400 `VALIDATION_ERROR` | Malformed JSON, missing or invalid field, unknown field |
   | 404 `NOT_FOUND` / `UNKNOWN_SKU` | Item or order does not exist |
   | 405 `METHOD_NOT_ALLOWED` | Route exists, method does not |
   | 409 `ALREADY_EXISTS` / `INSUFFICIENT_STOCK` / `INVALID_TRANSITION` / `ORDER_CONFLICT` / `CONCURRENT_UPDATE` | Valid request that conflicts with current state |
   | 500 `INTERNAL_ERROR` | Unexpected failure; details go to the logs, not to the client |

5. A structured log line is written for every request, and the Lambda request id is
   returned in the `X-Request-Id` header so a client report can be matched to the logs.

## Data model

| Table | Key | Attributes |
|---|---|---|
| `Items` | `sku` (S) | `name`, `price` (2 dp), `stock`, `created`, `updated` |
| `Orders` | `id` (S, UUID) | `status`, `lines[]` (sku, name, qty, unit_price, line_total), `total`, `history[]`, `created`, `updated` |
| `StockMovements` | `id` (S, UUID) | `sku`, `qty`, `type` (IN/OUT), `reason`, `ref` (order id), `ts` (epoch ms) |

`StockMovements` has a GSI `sku-ts-index` (`sku` hash, `ts` range) for "history of one item,
newest first". Orders copy the name and unit price of each line when the order is
placed, so later menu changes never rewrite past orders.

## Consistency

Correctness rests on DynamoDB conditional writes and transactions ([ADR 0003](decisions/0003-transactions-and-stock-ledger.md)):

| Rule | How it is enforced |
|---|---|
| Stock never goes negative | `ConditionExpression: stock >= :qty` on every decrement |
| An order applies fully or not at all | One `TransactWriteItems` call: all line decrements + movements + the order |
| Customers pay the price they were quoted | The order transaction also requires `price = :quoted_price` |
| Every stock change is audited | Stock is only changed inside transactions that also write a movement |
| No lost updates on order status | Status writes are conditional on the status that was read |
| No ghost records | Updates and deletes require `attribute_exists(...)` |

## Deploying to real AWS

The Terraform has no emulator-specific settings. Locally, `make` points the AWS provider
at AWS Emulator through the standard environment variables (`AWS_ENDPOINT_URL`,
`AWS_SHARED_CREDENTIALS_FILE`, `AWS_CA_BUNDLE`), so the emulator runs exactly the
configuration that would ship, point-in-time recovery included. `make apply TARGET=aws`
leaves those variables out and uses the normal AWS credential chain.

The provider's `allowed_account_ids` defaults to the emulator's fixed account
(`000000000000`), so a `terraform apply` with real credentials fails before it changes
anything. To deploy to AWS, set `TF_VAR_allowed_account_ids='["<account-id>"]'`.
Nothing AWS-reserved (credentials, region, endpoint) is set in the Lambda environment.

This path passes `terraform validate` but has not yet been deployed to a real account.
Before a production deployment, it also needs:

- **Remote state:** an S3 backend with locking. State is currently local, which only suits the emulator.
- **Authentication:** a Cognito authorizer or API keys with usage plans.
- **Restricted CORS:** `cors_allow_origin` set to the console's real origin.
- **Alarms:** on Lambda errors and throttles, and API Gateway 5xx.

## Known limits

- Listing items and orders uses `Scan`. That suits a single shop's menu and day of
  orders; at scale, orders need a GSI (status + created) and cursor pagination.
- `GET /stock/movements` returns the newest *n* records (default 50, max 200) without a
  continuation cursor.
- Orders are capped at 25 distinct items by DynamoDB's 100-action transaction limit.
