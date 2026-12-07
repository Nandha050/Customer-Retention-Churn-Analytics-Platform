
import os
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from starlette.datastructures import Headers, MutableHeaders

from backend import db, ingestion, ml
from backend.api import router
from backend.jobs import Worker
from backend import investigation, retention, voice  # Register workflow routes before mounting.

from backend.schemas import (
    CustomerInput,
    PredictionResponse
)


@asynccontextmanager
async def lifespan(application):
    engine = db.make_engine() if os.getenv("DATABASE_URL") else None
    application.state.engine = engine
    worker = Worker(engine) if engine else None
    application.state.worker = worker
    application.state.voice = None
    if worker:
        worker.start()
    try:
        if os.getenv("VOICE_ENABLED") == "1":
            application.state.voice = voice.VoiceRuntime()
            await application.state.voice.start()
        yield
    finally:
        if application.state.voice:
            await application.state.voice.close()
        if worker:
            worker.stop()
        if engine:
            engine.dispose()


app = FastAPI(
    title="Customer Churn Prediction API",
    version="1.0.0",
    description="XGBoost-based customer churn prediction and retention",
    lifespan=lifespan,
)
app.include_router(router)


class RequestLimits:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        request_id = str(uuid4())
        received = 0
        limit = ingestion.MAX_BYTES + 65_536

        async def send_with_id(message):
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message)["X-Request-ID"] = request_id
            await send(message)

        async def limited_receive():
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > limit:
                raise HTTPException(413, "Request exceeds byte limit")
            return message

        length = Headers(scope=scope).get("content-length", "")
        if length and (not length.isdecimal() or len(length) > 16):
            return await JSONResponse({"detail": "Invalid Content-Length"}, 400)(scope, receive, send_with_id)
        if length and int(length) > limit:
            return await JSONResponse({"detail": "Request exceeds byte limit"}, 413)(scope, receive, send_with_id)
        await self.app(scope, limited_receive, send_with_id)


app.add_middleware(RequestLimits)
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv("CHURN_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(","),
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "Authorization", "Idempotency-Key"],
    expose_headers=["X-Request-ID"],
)


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    if request.url.path == "/predict":
        from fastapi.exception_handlers import request_validation_exception_handler

        return await request_validation_exception_handler(request, exc)
    errors = [{"loc": error["loc"], "type": error["type"]} for error in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": errors})


@app.exception_handler(SQLAlchemyError)
async def database_error(request, exc):
    return JSONResponse(status_code=503, content={"detail": "Database operation unavailable"})


@app.get("/ready")
def ready():
    if ml.model is None or app.state.engine is None:
        raise HTTPException(503, "Model or database unavailable")
    with app.state.engine.connect() as connection:
        connection.execute(select(db.jobs.c.id).limit(1))
    return {"status": "ready"}


@app.get("/")
def root():
    return {
        "message": "Customer Churn Prediction API",
        "status": "running"
    }


@app.get("/health")
def health():
    return {
        "status": "healthy",
        "model_loaded": ml.model is not None,
        "model_name": "XGBoost",
        "threshold": ml.threshold,
        "features": len(ml.features)
    }


@app.post(
    "/predict",
    response_model=PredictionResponse
)
def predict(customer: CustomerInput):
    if ml.model is None:
        raise HTTPException(503, "Prediction model unavailable")

    try:
        # Generate probability
        probability = float(
            ml.probabilities([customer.model_dump()])[0]
        )

        # Apply our selected threshold
        prediction = int(
            probability >= ml.threshold
        )

        label = (
            "Likely to Churn"
            if prediction == 1
            else "Likely to Stay"
        )

        return PredictionResponse(
            churn_probability=round(
                probability, 4
            ),
            churn_prediction=prediction,
            prediction_label=label,
            threshold=ml.threshold,
            model_name="XGBoost"
        )

    except (ValueError, TypeError) as exc:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid prediction input: {exc}"
        ) from exc
