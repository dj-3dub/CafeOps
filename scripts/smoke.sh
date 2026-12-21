#!/usr/bin/env bash
# End-to-end smoke test against a deployed CafeOps API (AWS Emulator or AWS).
# Exercises every route through API Gateway -> Lambda -> DynamoDB, including the
# failure paths that matter: overselling, partial orders, invalid transitions.
#
# Usage: scripts/smoke.sh <api-base-url>
set -euo pipefail

API="${1:?usage: smoke.sh <api-base-url>}"
API="${API%/}"
for tool in curl jq; do
  command -v "$tool" >/dev/null || { echo "smoke.sh needs $tool" >&2; exit 2; }
done

SKU="SMK-$(date +%s)" # unique per run, so the test never collides with real data
OUT="$(mktemp)"
trap 'rm -f "$OUT"' EXIT
PASSED=0
FAILED=0
BODY=""
STATUS=""

call() { # call METHOD PATH [JSON]
  local args=(-sS -o "$OUT" -w '%{http_code}' -X "$1" "$API$2")
  if [[ $# -ge 3 ]]; then args+=(-H 'Content-Type: application/json' -d "$3"); fi
  STATUS="$(curl "${args[@]}")"
  BODY="$(cat "$OUT")"
}

check() { # check DESCRIPTION EXPECTED_STATUS [JQ_EXPRESSION_THAT_MUST_BE_TRUE]
  local ok=1
  [[ "$STATUS" == "$2" ]] || ok=0
  if [[ $ok -eq 1 && $# -ge 3 ]]; then
    jq -e "$3" >/dev/null 2>&1 <<<"$BODY" || ok=0
  fi
  if [[ $ok -eq 1 ]]; then
    PASSED=$((PASSED + 1))
    printf '  \033[32mPASS\033[0m %s\n' "$1"
  else
    FAILED=$((FAILED + 1))
    printf '  \033[31mFAIL\033[0m %s (HTTP %s, wanted %s)\n       %s\n' "$1" "$STATUS" "$2" "$BODY"
  fi
}

echo "Smoke testing $API"

echo "Items"
call POST /items "{\"sku\":\"$SKU\",\"name\":\"Smoke Test Roast\",\"price\":5.25,\"stock\":10}"
check "create item" 201 '.stock == 10 and .price == 5.25'
call POST /items "{\"sku\":\"$SKU\",\"name\":\"Duplicate\",\"price\":1,\"stock\":1}"
check "duplicate SKU rejected" 409 '.error.code == "ALREADY_EXISTS"'
call GET "/items/$SKU"
check "get item" 200 '.name == "Smoke Test Roast"'
call GET /items
check "list items" 200 "map(.sku) | index(\"$SKU\") != null"
call PUT "/items/$SKU" '{"price":5.50}'
check "update price" 200 '.price == 5.5'
call POST /items '{"sku":"bad sku","name":"x","price":1}'
check "invalid input rejected" 400 '.error.code == "VALIDATION_ERROR"'

echo "Stock"
call POST /stock/in "{\"sku\":\"$SKU\",\"qty\":5,\"reason\":\"delivery\"}"
check "stock in" 200 '.item.stock == 15'
call POST /stock/out "{\"sku\":\"$SKU\",\"qty\":3,\"reason\":\"waste\"}"
check "stock out" 200 '.item.stock == 12'
call POST /stock/out "{\"sku\":\"$SKU\",\"qty\":999}"
check "overselling blocked" 409 '.error.code == "INSUFFICIENT_STOCK"'
call GET "/stock/movements?sku=$SKU"
check "movement ledger" 200 'length == 3 and .[0].reason == "waste"'

echo "Orders"
call POST /orders "{\"items\":[{\"sku\":\"$SKU\",\"qty\":2}]}"
check "place order" 201 '.status == "PLACED" and .total == 11'
ORDER_ID="$(jq -r .id <<<"$BODY")"
call POST /orders "{\"items\":[{\"sku\":\"$SKU\",\"qty\":1},{\"sku\":\"$SKU-X\",\"qty\":1}]}"
check "unknown SKU rejects the whole order" 404 '.error.code == "UNKNOWN_SKU"'
call GET "/items/$SKU"
check "stock reflects only the successful order" 200 '.stock == 10'
call PATCH "/orders/$ORDER_ID" '{"status":"COMPLETED"}'
check "cannot skip a status" 409 '.error.code == "INVALID_TRANSITION"'
call PATCH "/orders/$ORDER_ID" '{"status":"CANCELLED"}'
check "cancel order" 200 '.status == "CANCELLED"'
call GET "/items/$SKU"
check "cancel returned the stock" 200 '.stock == 12'
call GET "/orders/$ORDER_ID"
check "order history recorded" 200 '.history | length == 2'

echo "Platform"
STATUS="$(curl -sS -o /dev/null -w '%{http_code}' -X OPTIONS "$API/items" \
  -H 'Origin: http://localhost:8080' -H 'Access-Control-Request-Method: POST')"
BODY=""
check "CORS preflight" 200
call DELETE "/items/$SKU"
check "delete item" 204

echo
echo "Passed: $PASSED  Failed: $FAILED"
[[ $FAILED -eq 0 ]]
