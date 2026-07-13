import logging
import os
import signal
import time
import uuid
from contextlib import asynccontextmanager, contextmanager
from threading import Event

import psycopg
from fastapi import FastAPI, HTTPException, Request, Response, status
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from psycopg.rows import dict_row

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://app_user:app_password@localhost:5432/accounts",
)
draining = Event()
logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
logger = logging.getLogger("account-service")

REQUESTS = Counter(
    "account_service_http_requests_total",
    "Total HTTP requests",
    ["method", "route", "status"],
)
LATENCY = Histogram(
    "account_service_http_request_duration_seconds",
    "HTTP request latency",
    ["method", "route"],
)


@contextmanager
def db():
    connection = psycopg.connect(
        DATABASE_URL,
        row_factory=dict_row,
        connect_timeout=3,
    )
    try:
        yield connection
    finally:
        connection.close()


def database_ready() -> bool:
    try:
        with db() as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
                cursor.fetchone()
        return True
    except psycopg.Error:
        return False


def initialise_database() -> None:
    with db() as connection:
        with connection.cursor() as cursor:
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS accounts (
                    id BIGSERIAL PRIMARY KEY,
                    name VARCHAR(100) NOT NULL,
                    status VARCHAR(30) NOT NULL,
                    balance NUMERIC(12,2) NOT NULL DEFAULT 0,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
            """)
            cursor.execute("SELECT COUNT(*) AS count FROM accounts")
            if cursor.fetchone()["count"] == 0:
                cursor.executemany(
                    "INSERT INTO accounts(name,status,balance) VALUES (%s,%s,%s)",
                    [
                        ("Primary Account", "active", 1250.50),
                        ("Savings Account", "active", 5000.00),
                    ],
                )
        connection.commit()


def begin_shutdown(signum, _frame):
    logger.info("Received signal %s; entering draining mode", signum)
    draining.set()


signal.signal(signal.SIGTERM, begin_shutdown)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    try:
        initialise_database()
    except psycopg.Error:
        logger.exception("Database initialisation failed")
    yield
    draining.set()


app = FastAPI(title="Account Service", version="1.0.0", lifespan=lifespan)


@app.middleware("http")
async def observe(request: Request, call_next):
    request_id = request.headers.get("x-request-id", str(uuid.uuid4()))
    started = time.perf_counter()
    response = await call_next(request)
    route = getattr(request.scope.get("route"), "path", request.url.path)
    REQUESTS.labels(request.method, route, str(response.status_code)).inc()
    LATENCY.labels(request.method, route).observe(time.perf_counter() - started)
    response.headers["x-request-id"] = request_id
    return response


@app.get("/healthz")
def healthz():
    return {"status": "healthy"}


@app.get("/readyz")
def readyz(response: Response):
    if draining.is_set():
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "not-ready", "reason": "draining"}
    if not database_ready():
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "not-ready", "reason": "postgres unavailable"}
    return {"status": "ready"}


@app.get("/metrics", include_in_schema=False)
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.get("/api/accounts/{account_id}")
def get_account(account_id: int):
    try:
        with db() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT id,name,status,balance,created_at FROM accounts WHERE id=%s",
                    (account_id,),
                )
                account = cursor.fetchone()
    except psycopg.Error as error:
        raise HTTPException(503, "database unavailable") from error

    if account is None:
        raise HTTPException(404, "account not found")
    return dict(account)
