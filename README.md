# CafeOps

[![CI](https://github.com/dj-3dub/CafeOps/actions/workflows/ci.yml/badge.svg)](https://github.com/dj-3dub/CafeOps/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

A serverless inventory and ordering API for a coffee shop, built on **AWS Lambda,
API Gateway and DynamoDB**, defined in **Terraform**, and run locally on
**[AWS Emulator](https://aws.amazon.com/products/developer-tools/emulator/)**. A single
`make deploy` takes it from a clean machine to a tested, running API, with the same
Terraform configuration that targets a real AWS account.

The domain is small on purpose, so the effort goes into what makes a backend
trustworthy. Stock can never go negative, an order is never half-applied, and every
stock change is in an audit ledger. Each function has only the permissions it needs, and
every change is checked by unit tests, an end-to-end smoke test and CI.

![CafeOps console demo: placing an order, moving it through its states, and an order that fails atomically when stock runs out](docs/images/demo.gif)

*Recorded against the stack running on AWS Emulator, with `make media`. Midway through, a second order sent
straight to the API takes the bagels first. The next checkout fails as a whole, so the
espresso in it isn't charged either.*

## Highlights

- **All-or-nothing orders.** An order is one DynamoDB transaction. It decrements stock
  for every line, conditional on enough stock *and* on the price the customer was
  quoted, writes a ledger entry per line, and writes the order. If any line fails,
  nothing changes, and the API says which item failed and why.
- **Audited stock.** Stock changes only through deliveries, adjustments, orders and
  cancellations, and each change writes to the `StockMovements` ledger in the same
  transaction. A GSI serves "history for this item, newest first".
- **Order state machine.** `PLACED → PREPARING → READY → COMPLETED`, with `CANCELLED`
  allowed before `READY`. Cancelling returns the stock. Status updates use optimistic
  concurrency, so two people can't overwrite each other's change.
- **Least-privilege IAM.** One role per function, generated from a per-function
  permissions list. The `stock` function cannot read orders, and no function can delete a table.
- **Consistent API behaviour.** Shared request parsing, validation, JSON error codes,
  CORS, request ids and structured logging for all routes, applied by one decorator.
- **Tested at two levels.** 33 unit tests run against an in-memory DynamoDB (moto) in
  seconds, and a 19-check smoke test exercises the deployed stack end to end, including
  overselling, partial orders and invalid transitions.
- **CI that deploys.** GitHub Actions lints, unit-tests, validates Terraform, then
  deploys the whole stack to AWS Emulator, smoke-tests it, and checks that a re-plan shows no drift.

## Architecture

```mermaid
flowchart LR
    client["Web console / curl"] -->|HTTPS| apigw["API Gateway<br/>(REST)"]
    apigw -->|"/items"| items["λ items"]
    apigw -->|"/orders"| orders["λ orders"]
    apigw -->|"/stock"| stock["λ stock"]
    items --> tItems[("Items")]
    orders --> tItems
    orders --> tOrders[("Orders")]
    stock --> tItems
    items & orders & stock --> tMoves[("StockMovements<br/>+ GSI sku-ts")]
```

Details: [docs/architecture.md](docs/architecture.md), covering the request lifecycle,
data model, consistency rules, and what changes for a production deployment.
Design reasoning is in the [decision records](docs/decisions/README.md).

## Quick start

Prerequisites: Docker, Terraform ≥ 1.6, Python ≥ 3.12, `curl`, `jq`. Run `make doctor` to check.

```bash
make deploy   # start AWS Emulator, deploy with Terraform, seed the menu, run the smoke test
make ui       # web console at http://localhost:8080
make down     # stop and reset
```

The first `make deploy` builds the emulator image from a pinned, checksum-verified
package (about 270 MB). Without Docker, `make check` runs linting and the unit tests.

![CafeOps console](docs/images/console.png)

## API

Base URL: on the emulator, `eval "$(make -s env)"` sets `$API` (and the CA bundle curl
needs); on AWS, `terraform -chdir=infra/terraform output -raw api_endpoint`.

| Method | Path | Description |
|---|---|---|
| `GET` | `/items` | List the menu |
| `POST` | `/items` | Create an item `{sku, name, price, stock?}` |
| `GET` | `/items/{sku}` | Get one item |
| `PUT` | `/items/{sku}` | Update `{name?, price?}`. Stock is not editable here |
| `DELETE` | `/items/{sku}` | Delete an item |
| `POST` | `/stock/in` | Receive stock `{sku, qty, reason?}` |
| `POST` | `/stock/out` | Remove stock (waste, breakage) `{sku, qty, reason?}` |
| `GET` | `/stock/movements?sku=…&limit=…` | Ledger for one item, newest first |
| `GET` | `/orders?status=…` | List orders, newest first |
| `POST` | `/orders` | Place an order `{items: [{sku, qty}]}` |
| `GET` | `/orders/{id}` | Get one order with its status history |
| `PATCH` | `/orders/{id}` | Change status `{status}` |

```bash
$ curl -s -X POST "$API/orders" -H 'Content-Type: application/json' \
    -d '{"items":[{"sku":"ESP-001","qty":2},{"sku":"BAG-001","qty":500}]}'
{
  "error": {
    "code": "INSUFFICIENT_STOCK",
    "message": "Not enough stock to fulfil the order",
    "details": [{"sku": "BAG-001", "reason": "insufficient_stock", "requested": 500, "available": 12}]
  }
}
```

The espresso line in that request was not charged either.

## Project layout

```text
src/
  common/       http.py (decorator, errors, CORS, logging) · validation.py · ledger.py · dynamodb.py
  handlers/     items.py · orders.py · stock.py (one Lambda each)
tests/          unit tests against moto (in-memory DynamoDB)
infra/terraform/
  lambda.tf     the `functions` map: routes, permissions, packaging
  iam.tf        per-function roles generated from that map
  api_gateway.tf · dynamodb.tf · providers.tf · variables.tf · outputs.tf
infra/emulator/ Dockerfile for the pinned AWS Emulator
scripts/        seed.py · smoke.sh · ui_server.py (serves the console, proxies the API)
                record_media.py (re-records the README demo and screenshot)
webui/          single-file React console
docs/           architecture, runbook, decision records
```

## Testing

| Layer | What it covers | Run |
|---|---|---|
| Lint | ruff (Python), `terraform fmt` | `make lint` |
| Unit | 33 tests: validation, transactions and rollback, state machine, ledger, error mapping, CORS | `make test` |
| Integration | 19 checks against the deployed API through API Gateway | `make smoke` |
| Drift | Re-running `terraform plan` after apply must show no changes | `make drift` |

## Roadmap

- **Authentication:** a Cognito authorizer for staff, and API keys with usage plans for integrations.
- **Real AWS deployment:** the S3 remote-state backend, then `make apply TARGET=aws` with
  the account ID in `TF_VAR_allowed_account_ids`.
  The Terraform is written for it (see [architecture](docs/architecture.md#deploying-to-real-aws))
  but has not yet been deployed to a real account.
- **Alerts:** CloudWatch alarms on Lambda errors and API 5xx, and low-stock events through EventBridge and SNS.
- **Scaling the order list:** a GSI on order status and creation time, plus cursor pagination.

## License

[MIT](LICENSE) © Timothy Heverin
