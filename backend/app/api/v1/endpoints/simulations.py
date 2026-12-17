from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import ensure_device_assigned, require_permission
from app.models.simulation import SimulationRecord
from app.schemas.simulation import SimulationResponse
from app.services.auth_service import OperatorPrincipal
from app.services.command_service import get_command_details
from app.services.simulation_service import (
	SimulationAlreadyExistsError,
	SimulationBlockedError,
	SimulationCommandNotFoundError,
	SimulationWorkflowError,
	simulate_command,
)

router = APIRouter(prefix="/commands", tags=["simulations"])


@router.post(
	"/{command_id}/simulate",
	response_model=SimulationResponse,
	status_code=status.HTTP_200_OK,
)
def request_simulation(
	command_id: UUID,
	operator: OperatorPrincipal = Depends(require_permission("simulation:run")),
) -> SimulationRecord:
	summary = get_command_details(command_id)
	if summary is None:
		raise HTTPException(
			status_code=status.HTTP_404_NOT_FOUND,
			detail={"code": "COMMAND_NOT_FOUND", "message": "The command does not exist."},
		)
	ensure_device_assigned(operator, summary.target)
	try:
		return simulate_command(command_id)
	except SimulationCommandNotFoundError as error:
		raise HTTPException(
			status_code=status.HTTP_404_NOT_FOUND,
			detail={"code": error.code, "message": str(error)},
		) from error
	except SimulationBlockedError as error:
		raise HTTPException(
			status_code=status.HTTP_409_CONFLICT,
			detail={"code": error.code, "message": error.reason},
		) from error
	except SimulationAlreadyExistsError as error:
		raise HTTPException(
			status_code=status.HTTP_409_CONFLICT,
			detail={"code": error.code, "message": str(error)},
		) from error
	except SimulationWorkflowError as error:
		raise HTTPException(
			status_code=status.HTTP_409_CONFLICT,
			detail={"code": error.code, "message": str(error)},
		) from error
