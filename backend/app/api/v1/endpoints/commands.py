from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.deps import ensure_device_assigned, require_any_permission, require_permission
from app.repositories.operator_device_repository import is_registered_device
from app.schemas.command import (
	CommandReceivedResponse,
	CommandRequest,
	CommandSummaryResponse,
)
from app.schemas.execution import ExecutionResponse
from app.services.auth_service import OperatorPrincipal
from app.services.command_service import (
	get_command_details,
	list_commands,
	register_command_with_decision,
)
from app.services.execution_service import (
	ExecutionAlreadyExistsError,
	ExecutionBlockedError,
	ExecutionCommandNotFoundError,
	ExecutionGatewayError,
	ExecutionWorkflowError,
	execute_command,
)

router = APIRouter(prefix="/commands", tags=["commands"])


@router.post(
	"",
	response_model=CommandReceivedResponse,
	status_code=status.HTTP_202_ACCEPTED,
)
def receive_command(
	command: CommandRequest,
	operator: OperatorPrincipal = Depends(require_permission("commands:submit")),
) -> CommandReceivedResponse:
	if not is_registered_device(command.target):
		raise HTTPException(
			status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
			detail={
				"code": "UNREGISTERED_TARGET_DEVICE",
				"message": f"Target device '{command.target}' is not registered.",
			},
		)
	command_id, decision = register_command_with_decision(
		command.model_copy(update={"requested_by": str(operator.operator_id)})
	)
	return CommandReceivedResponse(
		command_id=command_id,
		status="RECEIVED",
		message="Command received; no device action has been executed.",
		decision=decision.decision,
		reason_code=decision.reason_code,
		reason=decision.reason,
	)


@router.get(
	"",
	response_model=list[CommandSummaryResponse],
	dependencies=[
		Depends(
			require_any_permission(
				"commands:submit",
				"commands:approve",
				"simulation:run",
				"audit:read",
			)
		)
	],
)
def read_commands(
	status_filter: str | None = Query(default=None, alias="status"),
	limit: int = Query(default=100, ge=1, le=500),
	offset: int = Query(default=0, ge=0),
) -> list[CommandSummaryResponse]:
	return list_commands(status_filter=status_filter, limit=limit, offset=offset)


@router.get(
	"/{command_id}",
	response_model=CommandSummaryResponse,
	dependencies=[
		Depends(
			require_any_permission(
				"commands:submit",
				"commands:approve",
				"simulation:run",
				"audit:read",
			)
		)
	],
)
def read_command(command_id: UUID) -> CommandSummaryResponse:
	summary = get_command_details(command_id)
	if summary is None:
		raise HTTPException(
			status_code=status.HTTP_404_NOT_FOUND,
			detail={"code": "COMMAND_NOT_FOUND", "message": "The command does not exist."},
		)
	return summary


@router.post(
	"/{command_id}/execute",
	response_model=ExecutionResponse,
	status_code=status.HTTP_200_OK,
)
def execute_approved_command(
	command_id: UUID,
	operator: OperatorPrincipal = Depends(require_permission("simulation:run")),
) -> ExecutionResponse:
	summary = get_command_details(command_id)
	if summary is None:
		raise HTTPException(
			status_code=status.HTTP_404_NOT_FOUND,
			detail={"code": "COMMAND_NOT_FOUND", "message": "The command does not exist."},
		)
	ensure_device_assigned(operator, summary.target)

	try:
		return execute_command(command_id, operator.operator_id)
	except ExecutionCommandNotFoundError as error:
		raise HTTPException(
			status_code=status.HTTP_404_NOT_FOUND,
			detail={"code": error.code, "message": str(error)},
		) from error
	except ExecutionBlockedError as error:
		raise HTTPException(
			status_code=status.HTTP_409_CONFLICT,
			detail={"code": error.code, "message": error.reason},
		) from error
	except ExecutionAlreadyExistsError as error:
		raise HTTPException(
			status_code=status.HTTP_409_CONFLICT,
			detail={"code": error.code, "message": str(error)},
		) from error
	except ExecutionGatewayError as error:
		raise HTTPException(
			status_code=status.HTTP_502_BAD_GATEWAY,
			detail={"code": error.code, "message": error.reason},
		) from error
	except ExecutionWorkflowError as error:
		raise HTTPException(
			status_code=status.HTTP_409_CONFLICT,
			detail={"code": error.code, "message": str(error)},
		) from error
