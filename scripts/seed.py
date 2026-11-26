#!/usr/bin/env python3
"""Load the sample menu into a deployed CafeOps API.

Idempotent: items that already exist are left unchanged, so it is safe to rerun.
Standard library only, so it runs without the dev virtualenv.

Usage: python3 scripts/seed.py <api-base-url>
"""

import json
import sys
import urllib.error
import urllib.request

MENU = [
    {"sku": "ESP-001", "name": "Espresso", "price": 3.50, "stock": 40},
    {"sku": "AME-001", "name": "Americano", "price": 3.75, "stock": 40},
    {"sku": "LAT-001", "name": "Latte", "price": 4.50, "stock": 30},
    {"sku": "CAP-001", "name": "Cappuccino", "price": 4.25, "stock": 30},
    {"sku": "CLD-001", "name": "Cold Brew", "price": 4.00, "stock": 20},
    {"sku": "CRO-001", "name": "Croissant", "price": 2.75, "stock": 15},
    {"sku": "MUF-001", "name": "Blueberry Muffin", "price": 2.50, "stock": 15},
    {"sku": "BAG-001", "name": "Bagel", "price": 1.75, "stock": 12},
]


def post(url: str, payload: dict) -> tuple[int, dict]:
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"}, method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read() or b"{}")


def main() -> int:
    if len(sys.argv) != 2 or not sys.argv[1].startswith("http"):
        print("Usage: python3 scripts/seed.py <api-base-url>", file=sys.stderr)
        return 2
    api = sys.argv[1].rstrip("/")
    created = existing = 0
    for item in MENU:
        status, body = post(f"{api}/items", item)
        if status == 201:
            created += 1
            print(f"created  {item['sku']:8} {item['name']}")
        elif status == 409:
            existing += 1
            print(f"exists   {item['sku']:8} {item['name']}")
        else:
            print(f"FAILED   {item['sku']:8} HTTP {status} {body}", file=sys.stderr)
            return 1
    print(f"Seed complete: {created} created, {existing} already present.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
