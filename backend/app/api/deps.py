from typing import Annotated

from fastapi import Depends, HTTPException, Security, status
from fastapi.security import OAuth2PasswordBearer

from app.repositories.operator_device_repository import (
	OperatorDeviceRepositoryError,
	is_device_assigned_to_operator,
)
from app.services.auth_service import (
	AuthenticationServiceError,
	OperatorPrincipal,
	validate_access_token,
)

oauth2_scheme = OAuth2PasswordBearer(
	tokenUrl="/api/v1/auth/token",
	scopes={
		"commands:submit": "Submit commands.",
		"commands:approve": "Approve or reject commands.",
		"simulation:run": "Run command simulations and execute eligible commands.",
		"device_state:read": "Read assigned device telemetry.",
		"telemetry:write": "Report assigned device telemetry.",
		"audit:read": "Read command audit records.",
		"operators:manage": "Manage operator accounts and roles.",
	},
	auto_error=False,
)


def get_current_operator(
	token: Annotated[str | None, Depends(oauth2_scheme)],
) -> OperatorPrincipal:
	if token is None:
		raise HTTPException(
			status_code=status.HTTP_401_UNAUTHORIZED,
			detail="Bearer authentication is required.",
			headers={"WWW-Authenticate": "Bearer"},
		)
	try:
		return validate_access_token(token)
	except AuthenticationServiceError as error:
		if error.code == "INVALID_TOKEN":
			raise HTTPException(
				status_code=status.HTTP_401_UNAUTHORIZED,
				detail="The bearer token is invalid or expired.",
				headers={"WWW-Authenticate": "Bearer"},
			) from error
		if error.code in {
			"AUTHENTICATION_DISABLED",
			"AUTHENTICATION_CONFIGURATION_INVALID",
		}:
			raise HTTPException(
				status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
				detail="Authentication is unavailable.",
			) from error
		raise HTTPException(
			status_code=status.HTTP_401_UNAUTHORIZED,
			detail="The bearer token is invalid or expired.",
			headers={"WWW-Authenticate": "Bearer"},
		) from error


CurrentOperator = Annotated[OperatorPrincipal, Depends(get_current_operator)]


def require_permission(permission: str):
	def permission_dependency(
		operator: Annotated[
			OperatorPrincipal,
			Security(get_current_operator, scopes=[permission]),
		],
	) -> OperatorPrincipal:
		if not operator.has_permission(permission):
			raise HTTPException(
				status_code=status.HTTP_403_FORBIDDEN,
				detail="The authenticated operator lacks the required permission.",
			)
		return operator

	return permission_dependency


def require_any_permission(*permissions: str):
	def permission_dependency(
		operator: Annotated[
			OperatorPrincipal,
			Security(get_current_operator, scopes=list(permissions)),
		],
	) -> OperatorPrincipal:
		if not any(operator.has_permission(permission) for permission in permissions):
			raise HTTPException(
				status_code=status.HTTP_403_FORBIDDEN,
				detail="The authenticated operator lacks any required permission.",
			)
		return operator

	return permission_dependency


def ensure_device_assigned(operator: OperatorPrincipal, device_id: str) -> None:
	try:
		assigned = is_device_assigned_to_operator(operator.operator_id, device_id)
	except OperatorDeviceRepositoryError:
		assigned = False
	if not assigned:
		raise HTTPException(
			status_code=status.HTTP_403_FORBIDDEN,
			detail="The operator is not assigned to this device.",
		)
