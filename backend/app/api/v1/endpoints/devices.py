from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.deps import ensure_device_assigned, require_permission
from app.integrations.device_gateway import DeviceGatewayError
from app.repositories.device_state_repository import (
	DeviceStateRepositoryError,
)
from app.repositories.operator_device_repository import (
	get_operator_device_assignments,
)
from app.schemas.device_state import DeviceState, PersistedDeviceState
from app.schemas.execution import DeviceSummaryResponse, FaultSimulationRequest
from app.services.auth_service import OperatorPrincipal
from app.services.execution_service import simulate_device_fault
from app.services.heartbeat_service import get_latest_heartbeat, record_heartbeat

router = APIRouter(prefix="/devices", tags=["devices"])


@router.get(
	"",
	response_model=list[DeviceSummaryResponse],
)
def list_assigned_devices(
	limit: int = Query(default=100, ge=1, le=500),
	offset: int = Query(default=0, ge=0),
	operator: OperatorPrincipal = Depends(require_permission("device_state:read")),
) -> list[DeviceSummaryResponse]:
	assignments = get_operator_device_assignments(operator.operator_id)
	return [
		DeviceSummaryResponse(
			device_id=assignment.device_id,
			assigned_at=assignment.assigned_at,
			state=get_latest_heartbeat(assignment.device_id),
		)
		for assignment in assignments[offset : offset + limit]
	]


@router.post(
	"/{device_id}/state",
	response_model=PersistedDeviceState,
)
def receive_device_state(
	device_id: str,
	state: DeviceState,
	operator: OperatorPrincipal = Depends(require_permission("telemetry:write")),
) -> PersistedDeviceState:
	ensure_device_assigned(operator, device_id)
	if state.device_id != device_id:
		raise HTTPException(
			status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
			detail={
				"code": "DEVICE_ID_MISMATCH",
				"message": "Path device_id must match the device_id in the state body.",
			},
		)
	try:
		return record_heartbeat(
			state,
			provenance="OPERATOR_REPORTED",
			reporter_operator_id=operator.operator_id,
		)
	except DeviceStateRepositoryError as error:
		if error.code == "STATE_TIMESTAMP_IN_FUTURE":
			raise HTTPException(
				status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
				detail={
					"code": error.code,
					"message": "State timestamp must not be later than server time.",
				},
			) from error
		raise HTTPException(
			status_code=status.HTTP_409_CONFLICT,
			detail={
				"code": error.code,
				"message": "State timestamp must be newer than the stored device state.",
			},
		) from error


@router.get(
	"/{device_id}/state",
	response_model=PersistedDeviceState,
)
def read_device_state(
	device_id: str,
	operator: OperatorPrincipal = Depends(require_permission("device_state:read")),
) -> PersistedDeviceState:
	ensure_device_assigned(operator, device_id)
	state = get_latest_heartbeat(device_id)
	if state is None:
		raise HTTPException(
			status_code=status.HTTP_404_NOT_FOUND,
			detail={
				"code": "DEVICE_STATE_NOT_FOUND",
				"message": "No valid state is stored for this device.",
			},
		)
	return state


@router.post(
	"/{device_id}/simulate-fault",
	response_model=PersistedDeviceState,
)
def inject_simulated_device_fault(
	device_id: str,
	payload: FaultSimulationRequest,
	operator: OperatorPrincipal = Depends(require_permission("telemetry:write")),
) -> PersistedDeviceState:
	ensure_device_assigned(operator, device_id)
	try:
		return simulate_device_fault(device_id, payload.preset, operator.operator_id)
	except DeviceGatewayError as error:
		raise HTTPException(
			status_code=status.HTTP_502_BAD_GATEWAY,
			detail={"code": error.code, "message": error.message},
		) from error
