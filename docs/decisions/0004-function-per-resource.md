# 0004: One Lambda per resource, routing inside the function

**Status:** Accepted

## Context
The options were one function per route (about 12 functions), one function for the whole
API, or one function per resource.

## Decision
One function per resource (`items`, `orders`, `stock`). API Gateway sends `/{resource}`
and `/{resource}/{proxy+}` to that function, which routes on method and path. Shared
behaviour (parsing, validation, error mapping, CORS, logging) lives in `src/common` and
is applied with one decorator, `api_handler`.

## Consequences
- Three deployable units, each with its own IAM role, log group and package. A change
  to `orders` does not redeploy `items`.
- Fewer cold-start pools than one function per route, and the API Gateway config stays
  small (Terraform generates it with `for_each`).
- Routing happens in code, so per-route settings such as separate memory sizes or IAM
  per route are not available. That level of granularity is not needed here.
