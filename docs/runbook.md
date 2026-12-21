# Runbook

## Everyday commands

| Task | Command |
|---|---|
| Check prerequisites | `make doctor` |
| Lint + unit tests (no Docker) | `make check` |
| Start AWS Emulator, deploy, seed, smoke test | `make deploy` |
| Redeploy after a code or Terraform change | `make apply` |
| Smoke test the running stack | `make smoke` |
| Check Terraform state matches the stack | `make drift` |
| Open the web console | `make ui`, then http://localhost:8080 |
| Stop everything and reset state | `make down` |
| Re-record the README demo GIF and screenshot | `make down up apply seed media` (needs Google Chrome) |

## Inspecting a running stack

The emulator writes new credentials and a new CA certificate every time it starts.
`make env` prints the exports that point the AWS CLI and curl at the current ones, and
sets `$API`:

```bash
eval "$(make -s env)"
curl -s "$API/items" | jq
curl -s "$API/stock/movements?sku=ESP-001" | jq
```

Lambda logs: one JSON line per request, with the same id as the `X-Request-Id` response header.

```bash
aws logs tail /aws/lambda/cafeops-orders --follow
```

DynamoDB directly:

```bash
aws dynamodb scan --table-name Items
```

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `make up` fails at `sha256sum -c` | The downloaded package does not match the pinned checksum. Do not remove the check: re-run, and if it persists, see the upgrade steps in `infra/emulator/Dockerfile`. |
| After the emulator restarts, `make plan` wants to add every resource and the API returns nothing | The emulator keeps nothing between runs. Run `make apply seed` to rebuild, or `make down && make deploy` for a clean start (`make down` also clears the local Terraform state). |
| Terraform says *AWS account ID not allowed* | It is talking to a different account from `allowed_account_ids`. With the emulator, run Terraform through `make` (or `eval "$(make -s env)"` first). For AWS, see [Deploying to real AWS](architecture.md#deploying-to-real-aws). |
| `aws` or `curl` reports a certificate error | The shell has a CA bundle from an earlier emulator run. Run `eval "$(make -s env)"` again. |
| Port 9297 already in use | Another emulator is running: `docker ps`, then stop it. |
| Emulator container exits with code 137 | It went over its 2 GiB memory cap and lost its state. Run `make down && make deploy`. |
| Web console says *API_BASE is not set* | Open it with `make ui`, which writes `webui/config.js` and proxies `/api` to the deployed API. |
| Smoke test fails on one check | The FAIL line prints the HTTP status and response body. Find the request in the function's log group to see the server side. |
| HTTP 500 `INTERNAL_ERROR` | Unexpected exception: the stack trace is in the function's log group, under the request id. |
