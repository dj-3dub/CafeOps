# 0002: One DynamoDB table per entity

**Status:** Accepted

## Context
DynamoDB best practice for high-scale systems is often *single-table design*: every
entity in one table, with overloaded keys shaped around the access patterns. It
minimises round trips but is harder to read, evolve and explain.

The access patterns here are few and simple:

| Access pattern | Served by |
|---|---|
| Get / update one item by SKU | `Items` primary key `sku` |
| List the menu | `Items` scan (tens of rows) |
| Get / update one order | `Orders` primary key `id` |
| List orders | `Orders` scan |
| Stock history for one SKU, newest first | `StockMovements` GSI `sku-ts-index` (`sku` + `ts`) |

## Decision
Use three tables (`Items`, `Orders`, `StockMovements`) with on-demand capacity, and a
GSI only where a query needs one.

## Consequences
- Each table maps to one concept, and IAM can be scoped per table (see 0005).
- Transactions span tables freely, so there is no consistency cost to the split.
- Listing uses `Scan`, which reads the whole table. That is fine for a menu and a day's
  orders, not for years of orders. The next step would be a GSI on
  `status` + `created` (or a date bucket) so listing becomes a `Query`, plus cursor
  pagination via `LastEvaluatedKey`.
