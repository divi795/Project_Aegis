from datetime import datetime, timezone

from app.repositories.operator_device_repository import assign_device_to_operator
from app.repositories.operator_repository import (
	assign_operator_role,
	create_operator_account,
	get_operator_account_by_username,
)
from app.schemas.device_state import DeviceState
from app.services.auth_service import hash_password
from app.services.heartbeat_service import get_latest_heartbeat, record_heartbeat

DEMO_OPERATORS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
	("operator", "AegisOperator!2026", ("requester", "approver", "simulator", "auditor")),
	("admin", "AegisAdmin!2026", ("operator_admin", "requester", "approver", "simulator", "auditor")),
	("requester", "AegisRequest!2026", ("requester",)),
	("approver", "AegisApprove!2026", ("approver",)),
	("simulator", "AegisSim!2026", ("simulator",)),
	("auditor", "AegisAudit!2026", ("auditor",)),
)

DEMO_DEVICES: tuple[str, ...] = ("motor-01", "pump-02")


def seed_demo_data() -> None:
	for username, password, roles in DEMO_OPERATORS:
		account = get_operator_account_by_username(username)
		if account is None:
			account = create_operator_account(
				username,
				hash_password(password),
				roles=roles,
			)
			print(f"Created operator '{username}' with roles: {', '.join(roles)}")
		else:
			for role in roles:
				assign_operator_role(account.operator_id, role)
			print(f"Verified existing operator '{username}'")

		if "simulator" in roles:
			for device_id in DEMO_DEVICES:
				assign_device_to_operator(account.operator_id, device_id)

	operator_account = get_operator_account_by_username("operator")
	if operator_account is not None:
		for device_id in DEMO_DEVICES:
			if get_latest_heartbeat(device_id) is None:
				record_heartbeat(
					DeviceState(
						device_id=device_id,
						connected=True,
						temperature=42.5,
						motor_running=False,
						emergency_stop=False,
						timestamp=datetime.now(timezone.utc),
					),
					provenance="OPERATOR_REPORTED",
					reporter_operator_id=operator_account.operator_id,
				)
				print(f"Seeded initial telemetry for '{device_id}'")


if __name__ == "__main__":
	seed_demo_data()
	print("Demo bootstrap complete.")
