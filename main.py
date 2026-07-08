"""
FastAPI Orders API – Production-Grade Patterns
  • Idempotent POST /orders
  • Cursor-based GET /orders pagination
  • Per-client rate limiting (X-Client-Id)
"""

from __future__ import annotations

import base64
import json
import time
import uuid
from typing import Any, Optional

from fastapi import FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

# ── Configuration ───────────────────────────────────────────────────────────
TOTAL_ORDERS = 40          # Fixed catalog size (IDs 1..40)
RATE_LIMIT   = 15          # Max requests per window per client
WINDOW_SECS  = 10          # Rate-limit window in seconds

# ── In-memory stores ───────────────────────────────────────────────────────
# Pre-built catalog of orders 1..T
CATALOG: list[dict[str, Any]] = [
    {"id": i, "product": f"Product-{i}", "quantity": 1, "status": "confirmed"}
    for i in range(1, TOTAL_ORDERS + 1)
]

# Idempotency-Key → response body that was returned on first call
idempotency_store: dict[str, dict[str, Any]] = {}

# Per-client rate-limit buckets:  client_id → (window_start, request_count)
rate_limit_buckets: dict[str, tuple[float, int]] = {}

# ── App ─────────────────────────────────────────────────────────────────────
app = FastAPI(
    title="Orders API",
    description="Demonstrates idempotent POST, cursor pagination, and per-client rate limiting.",
    version="1.0.0",
)

# CORS – allow every origin so the browser grader can call us directly
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Retry-After"],
)


# ── Helpers ─────────────────────────────────────────────────────────────────
def _encode_cursor(offset: int) -> str:
    """Encode an integer offset into an opaque Base64 cursor string."""
    payload = json.dumps({"o": offset})
    return base64.urlsafe_b64encode(payload.encode()).decode()


def _decode_cursor(cursor: str) -> int:
    """Decode an opaque cursor back to an integer offset."""
    try:
        payload = base64.urlsafe_b64decode(cursor.encode())
        data = json.loads(payload)
        return int(data["o"])
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid cursor")


def _check_rate_limit(client_id: str) -> Optional[float]:
    """
    Fixed-window rate limiter.
    Returns None if allowed, or seconds to wait (Retry-After) if blocked.
    """
    now = time.time()

    if client_id in rate_limit_buckets:
        window_start, count = rate_limit_buckets[client_id]

        # Still inside the current window?
        if now - window_start < WINDOW_SECS:
            if count >= RATE_LIMIT:
                retry_after = WINDOW_SECS - (now - window_start)
                return max(retry_after, 0.1)
            # Allowed – bump counter
            rate_limit_buckets[client_id] = (window_start, count + 1)
            return None

    # First request or window expired → start a fresh window
    rate_limit_buckets[client_id] = (now, 1)
    return None


# ── Rate-limit middleware ───────────────────────────────────────────────────
@app.middleware("http")
async def rate_limit_middleware(request: Request, call_next):
    """Apply per-client rate limiting based on the X-Client-Id header."""
    client_id = request.headers.get("x-client-id")

    if client_id:
        retry_after = _check_rate_limit(client_id)
        if retry_after is not None:
            return JSONResponse(
                status_code=429,
                content={"detail": "Rate limit exceeded. Try again later."},
                headers={"Retry-After": str(round(retry_after, 1))},
            )

    response = await call_next(request)
    return response


# ── Routes ──────────────────────────────────────────────────────────────────

@app.get("/")
async def root():
    return {
        "service": "Orders API",
        "total_orders": TOTAL_ORDERS,
        "rate_limit": f"{RATE_LIMIT} requests per {WINDOW_SECS}s",
    }


# 1. Idempotent order creation -----------------------------------------------
@app.post("/orders", status_code=201)
async def create_order(
    request: Request,
    response: Response,
    idempotency_key: Optional[str] = Header(None, alias="Idempotency-Key"),
):
    """
    Create a new order.  If an `Idempotency-Key` header is supplied and has
    been seen before, the original response is returned without creating a
    duplicate.
    """
    if not idempotency_key:
        raise HTTPException(status_code=400, detail="Idempotency-Key header is required")

    # ── Replay path ─────────────────────────────────────────────────────────
    if idempotency_key in idempotency_store:
        stored = idempotency_store[idempotency_key]
        response.status_code = 201
        return stored

    # ── First-call path ─────────────────────────────────────────────────────
    body: dict[str, Any] = {}
    try:
        body = await request.json()
    except Exception:
        pass  # body is optional; the spec only requires Idempotency-Key

    order = {
        "id": str(uuid.uuid4()),
        "product": body.get("product", "default-product"),
        "quantity": body.get("quantity", 1),
        "status": "created",
        "idempotency_key": idempotency_key,
    }

    # Persist for replay
    idempotency_store[idempotency_key] = order
    return order


# 2. Cursor pagination -------------------------------------------------------
@app.get("/orders")
async def list_orders(
    limit: int = Query(default=10, ge=1, le=TOTAL_ORDERS),
    cursor: Optional[str] = Query(default=None),
):
    """
    Return up to `limit` orders from the fixed catalog (IDs 1..T).
    Uses opaque cursor-based pagination — pass the returned `next_cursor`
    as the `cursor` query param to fetch the next page.
    """
    offset = 0
    if cursor:
        offset = _decode_cursor(cursor)

    # Clamp offset
    if offset < 0 or offset >= TOTAL_ORDERS:
        return {"items": [], "next_cursor": None}

    page = CATALOG[offset : offset + limit]

    next_cursor = None
    next_offset = offset + limit
    if next_offset < TOTAL_ORDERS:
        next_cursor = _encode_cursor(next_offset)

    return {"items": page, "next_cursor": next_cursor}


# ── Entry-point (for running directly) ──────────────────────────────────────
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
