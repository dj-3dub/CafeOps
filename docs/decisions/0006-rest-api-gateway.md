# 0006: API Gateway REST API rather than HTTP API

**Status:** Accepted

## Context
API Gateway offers REST APIs (v1) and the cheaper, lower-latency HTTP APIs (v2).

## Decision
Use a REST API with Lambda proxy integration, stage-level throttling and MOCK
integrations for CORS preflight.

## Consequences
- REST APIs support features a production version of this service would want: usage
  plans and API keys per client, request validation, WAF attachment and per-method
  throttling. Stage throttling is already configured (`throttle_rate_limit`,
  `throttle_burst_limit`).
- Preflight `OPTIONS` requests are answered by API Gateway, so they never invoke Lambda.
- HTTP APIs would cost about 70% less per request and have built-in JWT authorizers.
  For a simple internal API without those needs, HTTP API would be the better choice.
- The API has no authentication yet. It is the top item on the roadmap: a Cognito user
  pool authorizer for staff, with an API key and usage plan for integrations.
