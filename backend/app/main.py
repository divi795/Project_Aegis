from contextlib import asynccontextmanager
import time
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.endpoints.health import detailed_health
from app.api.v1.router import router as api_v1_router
from app.core.config import get_cors_settings, get_gateway_settings
from app.core.logging import configure_logging, get_logger
from app.integrations.device_gateway import sync_simulated_gateway_from_db

configure_logging()
http_logger = get_logger("http")
startup_logger = get_logger("startup")


@asynccontextmanager
async def lifespan(_app: FastAPI):
	if get_gateway_settings().mode == "simulated":
		synced_count = sync_simulated_gateway_from_db()
		startup_logger.info(
			"Synchronized simulated device gateway from SQLite.",
			extra={"event": "gateway_sync", "devices_synced": synced_count},
		)
	yield


app = FastAPI(
	title="Project Aegis",
	version="1.0.0",
	description="Backend API for the Project Aegis command-security prototype.",
	lifespan=lifespan,
)

cors_settings = get_cors_settings()
app.add_middleware(
	CORSMiddleware,
	allow_origins=cors_settings.origins_list,
	allow_credentials=True,
	allow_methods=["*"],
	allow_headers=["*"],
)


@app.middleware("http")
async def request_logging_middleware(request: Request, call_next):
	request_id = request.headers.get("X-Request-ID") or uuid4().hex
	started = time.perf_counter()
	response = await call_next(request)
	duration_ms = round((time.perf_counter() - started) * 1000.0, 2)
	response.headers["X-Request-ID"] = request_id
	http_logger.info(
		"HTTP request completed.",
		extra={
			"event": "http_request",
			"request_id": request_id,
			"method": request.method,
			"path": request.url.path,
			"status_code": response.status_code,
			"duration_ms": duration_ms,
		},
	)
	return response


app.include_router(api_v1_router)


@app.get("/health", tags=["health"])
def health_check() -> dict[str, object]:
	return detailed_health()
