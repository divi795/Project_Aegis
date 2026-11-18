import getpass
from collections.abc import Callable

from app.models.operator import OperatorAccountRecord
from app.repositories.operator_repository import (
	VALID_OPERATOR_ROLES,
	OperatorRepositoryError,
	create_operator_account,
)
from app.services.auth_service import hash_password


class OperatorBootstrapError(Exception):
	def __init__(self, code: str) -> None:
		self.code = code
		super().__init__(code)


def provision_operator(
	username: str,
	password: str,
	password_confirmation: str,
	roles: tuple[str, ...],
) -> OperatorAccountRecord:
	if password != password_confirmation:
		raise OperatorBootstrapError("PASSWORD_CONFIRMATION_MISMATCH")
	if not roles:
		raise OperatorBootstrapError("AT_LEAST_ONE_ROLE_REQUIRED")
	invalid_roles = set(roles) - VALID_OPERATOR_ROLES
	if invalid_roles:
		raise OperatorBootstrapError("INVALID_ROLE")

	try:
		return create_operator_account(
			username,
			hash_password(password),
			roles=roles,
		)
	except OperatorRepositoryError as error:
		raise OperatorBootstrapError(error.code) from error
	except ValueError as error:
		raise OperatorBootstrapError("INVALID_OPERATOR_INPUT") from error


def main(
	*,
	input_func: Callable[[str], str] = input,
	password_prompt: Callable[[str], str] = getpass.getpass,
	output: Callable[[str], object] = print,
) -> int:
	username = input_func("Username: ")
	password = password_prompt("Password: ")
	password_confirmation = password_prompt("Confirm password: ")
	roles_text = input_func("Roles (comma-separated): ")
	roles = tuple(role.strip() for role in roles_text.split(",") if role.strip())

	try:
		account = provision_operator(
			username,
			password,
			password_confirmation,
			roles,
		)
	except OperatorBootstrapError as error:
		output(f"Operator creation failed: {error.code}.")
		return 1

	output(
		f"Operator created: {account.username} "
		f"(id={account.operator_id}, roles={', '.join(roles)})."
	)
	return 0


if __name__ == "__main__":
	raise SystemExit(main())