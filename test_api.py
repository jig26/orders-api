"""Quick smoke test for all three API patterns."""
import urllib.request
import urllib.error
import json

BASE = "http://localhost:8000"

# ── 1. Idempotency ──────────────────────────────────────────────────────────
print("=== Idempotency Test ===")
for attempt in range(2):
    req = urllib.request.Request(
        f"{BASE}/orders",
        data=json.dumps({"product": "Widget"}).encode(),
        headers={"Idempotency-Key": "dup-key-1", "Content-Type": "application/json"},
        method="POST",
    )
    resp = urllib.request.urlopen(req)
    body = json.loads(resp.read())
    print(f"  Attempt {attempt+1}: id={body['id']}, status={resp.status}")

# ── 2. Cursor Pagination ────────────────────────────────────────────────────
print("\n=== Pagination Test ===")
all_ids = []
cursor = None
page = 0
while True:
    url = f"{BASE}/orders?limit=7"
    if cursor:
        url += f"&cursor={cursor}"
    resp = urllib.request.urlopen(url)
    data = json.loads(resp.read())
    ids = [item["id"] for item in data["items"]]
    all_ids.extend(ids)
    page += 1
    print(f"  Page {page}: IDs {ids}, next_cursor={data['next_cursor']}")
    if not data["next_cursor"]:
        break
    cursor = data["next_cursor"]

print(f"  Total IDs collected: {len(all_ids)}")
print(f"  All IDs 1..40 present: {sorted(all_ids) == list(range(1, 41))}")

# ── 3. Rate Limiting ────────────────────────────────────────────────────────
print("\n=== Rate Limit Test ===")
client_id = "rate-test-client"
for i in range(16):
    req = urllib.request.Request(BASE + "/", headers={"X-Client-Id": client_id})
    try:
        resp = urllib.request.urlopen(req)
        print(f"  Request {i+1}: {resp.status}")
    except urllib.error.HTTPError as e:
        print(f"  Request {i+1}: {e.code} (Retry-After: {e.headers.get('Retry-After')})")

# Different client should still work
print("\n  Different client:")
req = urllib.request.Request(BASE + "/", headers={"X-Client-Id": "other-client"})
resp = urllib.request.urlopen(req)
print(f"  Request 1 (other-client): {resp.status}")
