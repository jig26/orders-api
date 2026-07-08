from fastapi import FastAPI, Header, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from uuid import uuid4
import time
import math
import base64

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Retry-After"],
)

TOTAL_ORDERS = 40
RATE_LIMIT = 15
WINDOW = 10  # seconds

# ---------------- Idempotency Store ----------------
idempotency_store = {}

# ---------------- Rate Limiting Store ----------------
client_requests = {}


def check_rate_limit(client_id: str):
    now = time.time()

    history = client_requests.get(client_id, [])

    # Keep only requests within the last WINDOW seconds
    history = [t for t in history if now - t < WINDOW]

    if len(history) >= RATE_LIMIT:
        retry = max(1, math.ceil(WINDOW - (now - history[0])))

        return JSONResponse(
            status_code=429,
            content={
                "error": "Rate limit exceeded"
            },
            headers={
                "Retry-After": str(retry)
            },
        )

    history.append(now)
    client_requests[client_id] = history

    return None


def encode_cursor(i: int) -> str:
    return base64.urlsafe_b64encode(str(i).encode()).decode()


def decode_cursor(cursor: str) -> int:
    try:
        return int(base64.urlsafe_b64decode(cursor.encode()).decode())
    except Exception:
        return 1


@app.post("/orders", status_code=201)
def create_order(
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    client_id: str = Header("anonymous", alias="X-Client-Id"),
):

    rate = check_rate_limit(client_id)
    if rate:
        return rate

    if idempotency_key in idempotency_store:
        return idempotency_store[idempotency_key]

    order = {
        "id": str(uuid4()),
        "status": "created"
    }

    idempotency_store[idempotency_key] = order

    return order


@app.get("/orders")
def list_orders(
    limit: int = Query(10, ge=1),
    cursor: str | None = None,
    client_id: str = Header("anonymous", alias="X-Client-Id"),
):

    rate = check_rate_limit(client_id)
    if rate:
        return rate

    start = 1

    if cursor:
        start = decode_cursor(cursor)

    end = min(start + limit - 1, TOTAL_ORDERS)

    items = []

    for i in range(start, end + 1):
        items.append({
            "id": i
        })

    next_cursor = None

    if end < TOTAL_ORDERS:
        next_cursor = encode_cursor(end + 1)

    return {
        "items": items,
        "next_cursor": next_cursor
    }


@app.get("/")
def root():
    return {
        "status": "ok"
    }
