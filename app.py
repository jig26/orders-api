from fastapi import FastAPI, Header, HTTPException, Response, Query
from fastapi.middleware.cors import CORSMiddleware
from uuid import uuid4
import time
import base64

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

TOTAL_ORDERS = 40
RATE_LIMIT = 15
WINDOW = 10  # seconds

# ---------- Idempotency ----------
idempotency_store = {}

# ---------- Rate Limiting ----------
client_requests = {}


def check_rate_limit(client_id: str, response: Response):
    now = time.time()

    history = client_requests.get(client_id, [])
    history = [t for t in history if now - t < WINDOW]

    if len(history) >= RATE_LIMIT:
        retry = WINDOW - (now - history[0])
        response.headers["Retry-After"] = str(max(1, int(retry)))
        raise HTTPException(status_code=429, detail="Rate limit exceeded")

    history.append(now)
    client_requests[client_id] = history


def encode_cursor(i: int):
    return base64.urlsafe_b64encode(str(i).encode()).decode()


def decode_cursor(c: str):
    try:
        return int(base64.urlsafe_b64decode(c.encode()).decode())
    except:
        return 1


@app.post("/orders", status_code=201)
def create_order(
    response: Response,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    client_id: str = Header("anonymous", alias="X-Client-Id"),
):

    check_rate_limit(client_id, response)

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
    response: Response,
    limit: int = Query(10, ge=1),
    cursor: str | None = None,
    client_id: str = Header("anonymous", alias="X-Client-Id"),
):

    check_rate_limit(client_id, response)

    start = 1

    if cursor:
        start = decode_cursor(cursor)

    end = min(start + limit - 1, TOTAL_ORDERS)

    items = [
        {
            "id": i
        }
        for i in range(start, end + 1)
    ]

    next_cursor = None

    if end < TOTAL_ORDERS:
        next_cursor = encode_cursor(end + 1)

    return {
        "items": items,
        "next_cursor": next_cursor,
    }


@app.get("/")
def root():
    return {"status": "ok"}