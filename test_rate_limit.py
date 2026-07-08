"""Fast rate-limit test using persistent HTTP connection."""
import http.client
import json

conn = http.client.HTTPConnection("localhost", 8000)

print("=== Fast Rate Limit Test (keep-alive) ===")
for i in range(17):
    conn.request("GET", "/", headers={"X-Client-Id": "fast-client"})
    resp = conn.getresponse()
    resp.read()  # drain body
    retry = resp.getheader("Retry-After")
    print(f"  Request {i+1}: {resp.status}" + (f"  Retry-After: {retry}" if retry else ""))

print("\n=== Different client should still work ===")
conn.request("GET", "/", headers={"X-Client-Id": "other-fast-client"})
resp = conn.getresponse()
resp.read()
print(f"  other-fast-client: {resp.status}")

conn.close()
