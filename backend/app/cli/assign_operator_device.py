from collections.abc import Callable

from app.repositories.operator_device_repository import (
	OperatorDeviceRepositoryError,
	assign_device_to_operator,
)
from app.repositories.operator_repository import (
	get_operator_account_by_username,
	get_operator_roles,
)


class OperatorDeviceProvisioningError(Exception):
	def __init__(self, code: str) -> None:
		self.code = code
		super().__init__(code)


def provision_operator_device(username: str, device_id: str) -> None:
	operator = get_operator_account_by_username(username)
	if operator is None:
		raise OperatorDeviceProvisioningError("OPERATOR_NOT_FOUND")

	roles = {role.role_name for role in get_operator_roles(operator.operator_id)}
	if "simulator" not in roles:
		raise OperatorDeviceProvisioningError("SIMULATOR_ROLE_REQUIRED")

	try:
		assign_device_to_operator(operator.operator_id, device_id)
	except OperatorDeviceRepositoryError as error:
		raise OperatorDeviceProvisioningError(error.code) from error


def main(
	*,
	input_func: Callable[[str], str] = input,
	output: Callable[[str], object] = print,
) -> int:
	username = input_func("Simulator username: ")
	device_id = input_func("Exact device ID to assign: ")
	try:
		provision_operator_device(username, device_id)
	except OperatorDeviceProvisioningError as error:
		output(f"Device assignment failed: {error.code}.")
		return 1

	output("Device assignment created.")
	return 0


if __name__ == "__main__":
	raise SystemExit(main())