import json
from datetime import datetime
from typing import Literal
from uuid import UUID

from app.db.session import get_connection
from app.models.audit_event import AuditEventRecord
from app.models.simulation import SimulationRecord
from app.repositories.audit_repository import insert_events

SimulationRepositoryErrorCode = Literal[
	"COMMAND_NOT_FOUND",
	"COMMAND_NOT_APPROVED",
	"SIMULATION_ALREADY_EXISTS",
]


class SimulationRepositoryError(Exception):
	def __init__(self, code: SimulationRepositoryErrorCode) -> None:
		self.code = code
		super().__init__(code)


def get_simulation(command_id: UUID) -> SimulationRecord | None:
	connection = get_connection()
	try:
		row = connection.execute(
			"""
			SELECT command_id, status, result_json, simulated_at
			FROM simulation_results WHERE command_id = ?
			""",
			(str(command_id),),
		).fetchone()
		if row is None:
			return None
		return SimulationRecord(
			command_id=UUID(row["command_id"]),
			status=row["status"],
			result=json.loads(row["result_json"]),
			simulated_at=datetime.fromisoformat(row["simulated_at"]),
		)
	finally:
		connection.close()


def save_simulation(
	simulation: SimulationRecord,
	audit_event: AuditEventRecord,
) -> SimulationRecord:
	connection = get_connection()
	try:
		connection.execute("BEGIN IMMEDIATE")
		command = connection.execute(
			"SELECT status FROM commands WHERE command_id = ?",
			(str(simulation.command_id),),
		).fetchone()
		if command is None:
			raise SimulationRepositoryError("COMMAND_NOT_FOUND")

		approval = connection.execute(
			"SELECT decision FROM approvals WHERE command_id = ?",
			(str(simulation.command_id),),
		).fetchone()
		if command["status"] == "ALLOW":
			if approval is not None:
				raise SimulationRepositoryError("COMMAND_NOT_APPROVED")
		elif command["status"] == "APPROVED":
			if approval is None or approval["decision"] != "APPROVE":
				raise SimulationRepositoryError("COMMAND_NOT_APPROVED")
		else:
			raise SimulationRepositoryError("COMMAND_NOT_APPROVED")

		existing = connection.execute(
			"SELECT 1 FROM simulation_results WHERE command_id = ?",
			(str(simulation.command_id),),
		).fetchone()
		if existing is not None:
			raise SimulationRepositoryError("SIMULATION_ALREADY_EXISTS")

		connection.execute(
			"""
			INSERT INTO simulation_results (
				command_id, status, result_json, simulated_at
			) VALUES (?, ?, ?, ?)
			""",
			(
				str(simulation.command_id),
				simulation.status,
				json.dumps(simulation.result, sort_keys=True),
				simulation.simulated_at.isoformat(),
			),
		)
		insert_events(connection, [audit_event])
		connection.commit()
		return simulation
	except Exception:
		connection.rollback()
		raise
	finally:
		connection.close()
