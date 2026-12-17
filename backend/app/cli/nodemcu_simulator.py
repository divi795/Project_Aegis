"""Standalone HTTP Virtual NodeMCU Simulator Server.

Run this on a separate port (default 8090) when you want to test Project Aegis
in `AEGIS_GATEWAY_MODE=nodemcu_http` over real HTTP + HMAC without physical hardware.
"""

import argparse
import hashlib
import hmac
import os
from datetime import datetime, timezone

import uvicorn
from fastapi import FastAPI, Header, HTTPException, Request, status
from pydantic import BaseModel

from app.integrations.device_gateway import (
	DeviceGatewayError,
	SimulatedNodeMcuGateway,
	SimulationFaultPreset,
)
from app.integrations.nodemcu.schemas import (
	NodeMcuActuationRequest,
	NodeMcuActuationResponse,
	NodeMcuHealthResponse,
	NodeMcuTelemetrySnapshot,
)


class FaultPayload(BaseModel):
	preset: SimulationFaultPreset


def create_simulator_app(shared_secret: str | None = None) -> FastAPI:
	gateway = SimulatedNodeMcuGateway()
	sim_app = FastAPI(title="Project Aegis Virtual NodeMCU Simulator", version="1.0.0")

	def _verify_signature(body: bytes, timestamp: str | None, signature: str | None) -> None:
		if not shared_secret:
			return
		if not timestamp or not signature:
			raise HTTPException(
				status_code=status.HTTP_401_UNAUTHORIZED,
				detail="Missing HMAC signature headers.",
			)
		expected = hmac.new(
			shared_secret.encode("utf-8"),
			timestamp.encode("utf-8") + b"." + body,
			hashlib.sha256,
		).hexdigest()
		if not hmac.compare_digest(expected, signature):
			raise HTTPException(
				status_code=status.HTTP_401_UNAUTHORIZED,
				detail="Invalid HMAC signature.",
			)

	@sim_app.get("/health", response_model=NodeMcuHealthResponse)
	def health() -> NodeMcuHealthResponse:
		return gateway.get_health()

	@sim_app.get("/devices/{device_id}/state", response_model=NodeMcuTelemetrySnapshot)
	def read_state(device_id: str) -> NodeMcuTelemetrySnapshot:
		return gateway.read_state(device_id)

	@sim_app.post("/execute", response_model=NodeMcuActuationResponse)
	async def execute(
		request: Request,
		x_aegis_timestamp: str | None = Header(default=None),
		x_aegis_signature: str | None = Header(default=None),
	) -> NodeMcuActuationResponse:
		raw_body = await request.body()
		_verify_signature(raw_body, x_aegis_timestamp, x_aegis_signature)
		actuation_req = NodeMcuActuationRequest.model_validate_json(raw_body)
		try:
			result = gateway.execute_action(
				command_id=actuation_req.command_id,
				device_id=actuation_req.device_id,
				action=actuation_req.action,
				parameters=actuation_req.parameters,
			)
		except DeviceGatewayError as error:
			raise HTTPException(
				status_code=status.HTTP_409_CONFLICT,
				detail={"code": error.code, "message": error.message},
			) from error
		return result.model_copy(update={"gateway_mode": "nodemcu_http"})

	@sim_app.post("/devices/{device_id}/fault", response_model=NodeMcuTelemetrySnapshot)
	def inject_fault(device_id: str, payload: FaultPayload) -> NodeMcuTelemetrySnapshot:
		return gateway.apply_fault_preset(device_id, payload.preset)

	return sim_app


def main() -> None:
	parser = argparse.ArgumentParser(description="Run Virtual NodeMCU HTTP Simulator")
	parser.add_argument("--host", default="127.0.0.1")
	parser.add_argument("--port", type=int, default=8090)
	parser.add_argument(
		"--secret",
		default=os.environ.get("AEGIS_GATEWAY_NODEMCU_SHARED_SECRET", ""),
	)
	args = parser.parse_args()
	sim_app = create_simulator_app(shared_secret=args.secret or None)
	print(
		f"[{datetime.now(timezone.utc).isoformat()}] "
		f"Virtual NodeMCU Simulator listening on http://{args.host}:{args.port}"
	)
	uvicorn.run(sim_app, host=args.host, port=args.port)


if __name__ == "__main__":
	main()
