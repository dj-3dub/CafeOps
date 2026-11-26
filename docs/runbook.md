# Runbook

## Everyday commands

| Task | Command |
|---|---|
| Check prerequisites | `make doctor` |
| Lint + unit tests (no Docker) | `make check` |
| Start LocalStack, deploy, seed, smoke test | `make deploy` |
| Redeploy after a code or Terraform change | `make apply` |
| Smoke test the running stack | `make smoke` |
| Open the web console | `make ui`, then http://localhost:8080 |
| Stop everything and reset state | `make down` |

## Inspecting a running stack

```bash
API=$(terraform -chdir=infra/terraform output -raw api_endpoint)
curl -s "$API/items" | jq
curl -s "$API/stock/movements?sku=ESP-001" | jq
```

Lambda logs: one JSON line per request, with the same id as the `X-Request-Id` response header.

```bash
export AWS_ACCESS_KEY_ID=test AWS_SECRET_ACCESS_KEY=test AWS_DEFAULT_REGION=us-east-1
aws --endpoint-url http://localhost:4566 logs tail /aws/lambda/cafeops-orders --follow
```

DynamoDB directly:

```bash
aws --endpoint-url http://localhost:4566 dynamodb scan --table-name Items
```

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `make up` fails with *License activation failed* | The LocalStack image is newer than 4.14 and needs a token. Keep the pinned tag in `docker-compose.yml`. See [ADR 0001](decisions/0001-pin-localstack.md). |
| `terraform apply` errors with *not found* after a restart | LocalStack lost its resources but Terraform state still lists them. Run `make down && make deploy`; `make down` clears the local state. |
| Port 4566 already in use | Another LocalStack is running: `docker ps`, then stop it. |
| First request after deploy is slow (several seconds) | Lambda cold start: LocalStack is pulling and starting the Python runtime container. Later requests are fast. |
| Web console says *API_BASE is not set* | Open it with `make ui`, which writes `webui/config.js` with the current API URL. |
| Smoke test fails on one check | The FAIL line prints the HTTP status and response body. Find the request in the function's log group to see the server side. |
| HTTP 500 `INTERNAL_ERROR` | Unexpected exception: the stack trace is in the function's log group, under the request id. |
