from fastapi import APIRouter, Depends, status

from app.api.deps import require_permission
from app.schemas.command import CommandReceivedResponse, CommandRequest
from app.services.auth_service import OperatorPrincipal
from app.services.command_service import register_command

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
	return CommandReceivedResponse(
		command_id=register_command(
			command.model_copy(update={"requested_by": str(operator.operator_id)})
		),
		status="RECEIVED",
		message="Command received; no device action has been executed.",
	)
