import os
import json
import time
import psycopg
import redis
from decimal import Decimal
from fastapi import FastAPI, Query
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

DATABASE_URL = os.environ["DATABASE_URL"]
REDIS_URL = os.environ["REDIS_URL"]

app = FastAPI(title="Catalog Search Demo")

# Bigger pool: 20 connections, with a short acquisition timeout
pool = ConnectionPool(
    DATABASE_URL,
    min_size=5,
    max_size=20,
    timeout=2.0,  # seconds to wait for a free connection before erroring
    kwargs={"row_factory": dict_row},
)

r = redis.Redis.from_url(REDIS_URL, decode_responses=True)
CACHE_TTL = 60

# Circuit breaker state
CB_FAILURE_THRESHOLD = 3
CB_RECOVERY_SECONDS = 30
cb = {"failures": 0, "open_until": 0.0}

stats = {"hits": 0, "misses": 0, "cache_skipped": 0, "pool_timeouts": 0}


def json_default(obj):
    if isinstance(obj, Decimal):
        return float(obj)
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


def cache_available() -> bool:
    """Circuit breaker: if Redis failed recently, skip it entirely."""
    return time.time() >= cb["open_until"]


def record_cache_failure():
    cb["failures"] += 1
    if cb["failures"] >= CB_FAILURE_THRESHOLD:
        cb["open_until"] = time.time() + CB_RECOVERY_SECONDS
        cb["failures"] = 0


def record_cache_success():
    cb["failures"] = 0


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/stats")
def get_stats():
    total = stats["hits"] + stats["misses"]
    hit_rate = stats["hits"] / total if total else 0
    return {
        "hits": stats["hits"],
        "misses": stats["misses"],
        "hit_rate": round(hit_rate, 4),
        "cache_skipped": stats["cache_skipped"],
        "pool_timeouts": stats["pool_timeouts"],
        "circuit_open": not cache_available(),
    }


@app.get("/products")
def search_products(q: str = Query("", min_length=0), limit: int = 20):
    cache_key = f"search:{q}:{limit}"

    # --- Cache read (with circuit breaker) ---
    if cache_available():
        try:
            cached = r.get(cache_key)
            if cached:
                stats["hits"] += 1
                record_cache_success()
                return json.loads(cached)
        except Exception:
            record_cache_failure()
    else:
        stats["cache_skipped"] += 1

    stats["misses"] += 1

    # --- DB read (with pool timeout handling) ---
    try:
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, name, category, price
                    FROM products
                    WHERE name ILIKE %s
                    ORDER BY id
                    LIMIT %s
                    """,
                    (f"%{q}%", limit),
                )
                rows = cur.fetchall()
    except psycopg_pool.PoolTimeout:
        stats["pool_timeouts"] += 1
        return {"error": "service busy, try again"}

    # --- Cache write (only if circuit is closed) ---
    if cache_available():
        try:
            r.set(cache_key, json.dumps(rows, default=json_default), ex=CACHE_TTL)
            record_cache_success()
        except Exception:
            record_cache_failure()

    return rows


@app.get("/products/{product_id}")
def get_product(product_id: int):
    try:
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id, name, category, price FROM products WHERE id = %s",
                    (product_id,),
                )
                row = cur.fetchone()
                if not row:
                    return {"error": "not found"}
                return row
    except psycopg_pool.PoolTimeout:
        stats["pool_timeouts"] += 1
        return {"error": "service busy, try again"}