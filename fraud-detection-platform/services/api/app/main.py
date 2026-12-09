import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from prometheus_client import generate_latest, CONTENT_TYPE_LATEST
from starlette.responses import Response

from app.core.config import get_settings
from app.core.database import engine
from app.core.logging import setup_logging, get_logger
from app.core.metrics import REGISTRY
from app.core.redis import close_redis, get_redis
from app.middleware.logging import LoggingMetricsMiddleware
from app.routers import (
    auth_router,
    transactions_router,
    merchant_router,
    review_router,
    admin_router,
    ml_router,
    ws_router,
)

setup_logging()
logger = get_logger(__name__)
settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("startup", environment=settings.environment)

    # Initialize Kafka producer
    try:
        from aiokafka import AIOKafkaProducer
        producer = AIOKafkaProducer(
            bootstrap_servers=settings.kafka_bootstrap_servers,
            acks="all",
            enable_idempotence=True,
            request_timeout_ms=5000,
            max_batch_size=16384,
        )
        await producer.start()
        app.state.kafka_producer = producer
        logger.info("kafka_producer_started")
    except Exception as e:
        logger.warning("kafka_producer_failed", error=str(e))
        app.state.kafka_producer = None

    # Warm up Redis
    try:
        redis = await get_redis()
        await redis.ping()
        logger.info("redis_connected")
    except Exception as e:
        logger.warning("redis_connection_failed", error=str(e))

    yield

    # Graceful shutdown
    logger.info("shutdown_started")
    if getattr(app.state, "kafka_producer", None):
        await app.state.kafka_producer.stop()
        logger.info("kafka_producer_stopped")
    await close_redis()
    logger.info("shutdown_complete")


app = FastAPI(
    title="GuardianPay Fraud Detection API",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(LoggingMetricsMiddleware)

# Routers
app.include_router(auth_router)
app.include_router(transactions_router)
app.include_router(merchant_router)
app.include_router(review_router)
app.include_router(admin_router)
app.include_router(ml_router)
app.include_router(ws_router)


@app.get("/health", tags=["ops"])
def health():
    return {"status": "ok", "service": "fraud-detection-api"}


@app.get("/ready", tags=["ops"])
def ready():
    try:
        from sqlalchemy import text
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return {"status": "ready"}
    except Exception as e:
        return JSONResponse(status_code=503, content={"status": "not ready", "error": str(e)})


@app.get("/metrics", tags=["ops"])
def metrics():
    data = generate_latest(REGISTRY)
    return Response(content=data, media_type=CONTENT_TYPE_LATEST)
