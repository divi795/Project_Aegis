from fastapi import APIRouter

from app.core.config import get_auth_settings, get_gateway_settings, get_safety_configuration
from app.db.session import get_connection
from app.integrations.device_gateway import DeviceGatewayError, get_device_gateway

router = APIRouter(prefix="/health", tags=["health"])


@router.get("")
def detailed_health() -> dict[str, object]:
	db_ok = False
	try:
		connection = get_connection()
		try:
			connection.execute("SELECT 1").fetchone()
			db_ok = True
		finally:
			connection.close()
	except Exception:
		db_ok = False

	gateway_settings = get_gateway_settings()
	gateway_status = "offline"
	gateway_detail: str | None = None
	try:
		gateway = get_device_gateway()
		gw_health = gateway.get_health()
		gateway_status = gw_health.status
	except DeviceGatewayError as error:
		gateway_detail = error.message

	auth_enabled = False
	try:
		auth_enabled = get_auth_settings().enabled
	except Exception:
		auth_enabled = False

	safety_configured = get_safety_configuration() is not None
	return {
		"status": "healthy" if db_ok else "degraded",
		"project": "Project Aegis",
		"version": "1.0.0",
		"database": "connected" if db_ok else "error",
		"auth_enabled": auth_enabled,
		"safety_configured": safety_configured,
		"gateway_mode": gateway_settings.mode,
		"gateway_status": gateway_status,
		"gateway_detail": gateway_detail,
	}
