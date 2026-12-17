from datetime import datetime, timezone
from uuid import UUID

from app.models.approval import ApprovalRecord
from app.repositories.approval_repository import (
	ApprovalRepositoryError,
	get_decision,
	save_decision,
)
from app.schemas.approval import ApprovalSubmission
from app.services.audit_service import build_approval_event, record_review_expired


class ApprovalWorkflowError(Exception):
	code: str


class CommandNotFoundError(ApprovalWorkflowError):
	code = "COMMAND_NOT_FOUND"


class CommandNotInReviewError(ApprovalWorkflowError):
	code = "COMMAND_NOT_IN_REVIEW"


class DuplicateDecisionError(ApprovalWorkflowError):
	code = "DECISION_ALREADY_RECORDED"


class CommandReviewExpiredError(ApprovalWorkflowError):
	code = "COMMAND_REVIEW_EXPIRED"


class ApprovalNotFoundError(ApprovalWorkflowError):
	code = "APPROVAL_NOT_FOUND"


def submit_decision(
	command_id: UUID,
	submission: ApprovalSubmission,
) -> ApprovalRecord:
	record = ApprovalRecord(
		command_id=command_id,
		decision=submission.decision,
		operator_id=submission.operator_id,
		decided_at=datetime.now(timezone.utc),
		reason=submission.reason,
	)
	audit_event = build_approval_event(record)
	try:
		return save_decision(record, audit_event)
	except ApprovalRepositoryError as error:
		if error.code == "COMMAND_REVIEW_EXPIRED":
			record_review_expired(command_id, submission.operator_id)
			raise CommandReviewExpiredError(
				"The command review window has expired."
			) from error
		error_types: dict[str, type[ApprovalWorkflowError]] = {
			"COMMAND_NOT_FOUND": CommandNotFoundError,
			"COMMAND_NOT_IN_REVIEW": CommandNotInReviewError,
			"DECISION_ALREADY_RECORDED": DuplicateDecisionError,
		}
		raise error_types[error.code]() from error


def retrieve_decision(command_id: UUID) -> ApprovalRecord:
	record = get_decision(command_id)
	if record is None:
		raise ApprovalNotFoundError("No approval decision exists for this command.")
	return record
