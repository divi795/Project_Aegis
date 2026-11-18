from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import require_permission

from app.repositories.device_state_repository import (
	DeviceStateRepositoryError,
)
from app.repositories.operator_device_repository import (
	OperatorDeviceRepositoryError,
	is_device_assigned_to_operator,
)
from app.schemas.device_state import DeviceState, PersistedDeviceState
from app.services.auth_service import OperatorPrincipal
from app.services.heartbeat_service import get_latest_heartbeat, record_heartbeat

router = APIRouter(prefix="/devices", tags=["devices"])


def _require_device_assignment(operator: OperatorPrincipal, device_id: str) -> None:
	try:
		assigned = is_device_assigned_to_operator(operator.operator_id, device_id)
	except OperatorDeviceRepositoryError:
		assigned = False
	if not assigned:
		raise HTTPException(
			status_code=status.HTTP_403_FORBIDDEN,
			detail="The operator is not assigned to this device.",
		)


@router.post(
	"/{device_id}/state",
	response_model=PersistedDeviceState,
)
def receive_device_state(
	device_id: str,
	state: DeviceState,
	operator: OperatorPrincipal = Depends(require_permission("telemetry:write")),
) -> PersistedDeviceState:
	_require_device_assignment(operator, device_id)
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
	_require_device_assignment(operator, device_id)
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
