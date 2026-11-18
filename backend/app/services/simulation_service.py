from datetime import datetime, timezone
from uuid import UUID

from app.models.simulation import SimulationRecord
from app.repositories.command_repository import get_command
from app.repositories.simulation_repository import (
	SimulationRepositoryError,
	get_simulation,
	save_simulation,
)
from app.schemas.safety import SafetyConfiguration, ExecutionEligibilityResult
from app.services.audit_service import build_simulation_event
from app.services.execution_guard_service import evaluate_execution_eligibility


class SimulationWorkflowError(Exception):
	code: str


class SimulationCommandNotFoundError(SimulationWorkflowError):
	code = "COMMAND_NOT_FOUND"


class SimulationAlreadyExistsError(SimulationWorkflowError):
	code = "SIMULATION_ALREADY_EXISTS"


class SimulationBlockedError(SimulationWorkflowError):
	def __init__(self, guard_result: ExecutionEligibilityResult) -> None:
		self.code = guard_result.reason_code
		self.reason = guard_result.reason
		super().__init__(self.reason)


def _simulate_in_process(action: str, target: str) -> dict[str, str]:
	return {
		"mode": "SIMULATION",
		"action": action,
		"target": target,
		"outcome": "SIMULATED",
		"physical_command_sent": "false",
	}


def simulate_command(
	command_id: UUID,
	safety_configuration: SafetyConfiguration | None = None,
	*,
	now: datetime | None = None,
) -> SimulationRecord:
	command = get_command(command_id)
	if command is None:
		raise SimulationCommandNotFoundError("The command does not exist.")
	if get_simulation(command_id) is not None:
		raise SimulationAlreadyExistsError("This command has already been simulated.")

	guard_result = evaluate_execution_eligibility(
		command_id,
		safety_configuration,
		now=now,
	)
	if guard_result.status != "EXECUTION_ELIGIBLE":
		raise SimulationBlockedError(guard_result)

	result = _simulate_in_process(command.action, command.target)
	simulation = SimulationRecord(
		command_id=command_id,
		status="SIMULATED",
		result=result,
		simulated_at=now or datetime.now(timezone.utc),
	)
	audit_event = build_simulation_event(simulation)
	try:
		return save_simulation(simulation, audit_event)
	except SimulationRepositoryError as error:
		if error.code == "SIMULATION_ALREADY_EXISTS":
			raise SimulationAlreadyExistsError(
				"This command has already been simulated."
			) from error
		if error.code == "COMMAND_NOT_FOUND":
			raise SimulationCommandNotFoundError("The command does not exist.") from error
		raise SimulationBlockedError(
			ExecutionEligibilityResult(
				status="BLOCKED",
				reason_code=error.code,
				reason="The command is no longer approved for simulation.",
			)
		) from error
