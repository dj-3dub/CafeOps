# 0003: DynamoDB transactions and an append-only stock ledger

**Status:** Accepted

## Context
The first version decremented stock one order line at a time. If line 2 failed, line 1
had already been taken, so stock leaked and the client got a 502. Stock could also be
changed directly with `PUT /items/{sku}`, leaving no record of why it changed.

## Decision
1. **Every stock change is a transaction** that updates `Items.stock` *and* writes a
   `StockMovements` record. Either both happen or neither does.
2. **Placing an order is a single transaction**: for each line, a conditional
   decrement (`stock >= qty AND price = :quoted_price`) plus an OUT movement, then the
   order itself. Cancelling an order is a transaction that restores the stock.
3. **Stock is read-only on `/items`**. It changes only through `/stock/in`, `/stock/out`
   and orders, so the ledger is complete.
4. **Order status is a state machine** (`PLACED → PREPARING → READY → COMPLETED`, with
   `CANCELLED` allowed before `READY`). Updates are conditional on the status that was
   read, which is optimistic concurrency control.

## Consequences
- Stock cannot go negative, an order is never partly applied, and every unit of stock
  can be traced to a delivery, sale, waste entry or cancellation.
- The price condition means a price change between pricing and committing an order
  fails the order (409), rather than charging a price the customer never saw.
- A DynamoDB transaction holds at most 100 actions, so an order is capped at 25 distinct
  items (2 actions per line + 1 for the order). Duplicate SKUs in a request are merged,
  because a transaction may touch each item only once.
- Transactional writes cost twice the write capacity of plain writes. That is worth it here.
- When a transaction is cancelled, the handler re-reads the items to return a specific
  reason (`insufficient_stock` with the available quantity, `price_changed`, `deleted`).
