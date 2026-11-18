from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import require_permission
from app.models.approval import ApprovalRecord
from app.schemas.approval import ApprovalResponse, ApprovalSubmission
from app.services.auth_service import OperatorPrincipal
from app.services.approval_service import (
	ApprovalNotFoundError,
	ApprovalWorkflowError,
	retrieve_decision,
	submit_decision,
)

router = APIRouter(prefix="/approvals", tags=["approvals"])


def _to_http_exception(error: ApprovalWorkflowError) -> HTTPException:
	status_code = (
		status.HTTP_404_NOT_FOUND
		if isinstance(error, (ApprovalNotFoundError,)) or error.code == "COMMAND_NOT_FOUND"
		else status.HTTP_409_CONFLICT
	)
	return HTTPException(
		status_code=status_code,
		detail={"code": error.code, "message": str(error)},
	)


@router.post(
	"/{command_id}",
	response_model=ApprovalResponse,
	status_code=status.HTTP_201_CREATED,
)
def create_approval(
	command_id: UUID,
	submission: ApprovalSubmission,
	operator: OperatorPrincipal = Depends(require_permission("commands:approve")),
) -> ApprovalRecord:
	try:
		return submit_decision(
			command_id,
			submission.model_copy(update={"operator_id": str(operator.operator_id)}),
		)
	except ApprovalWorkflowError as error:
		raise _to_http_exception(error) from error


@router.get(
	"/{command_id}",
	response_model=ApprovalResponse,
	dependencies=[Depends(require_permission("commands:approve"))],
)
def read_approval(command_id: UUID) -> ApprovalRecord:
	try:
		return retrieve_decision(command_id)
	except ApprovalWorkflowError as error:
		raise _to_http_exception(error) from error
