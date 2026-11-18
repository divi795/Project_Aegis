from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Final
from uuid import UUID

import jwt
from pydantic import ValidationError
from pwdlib import PasswordHash
from pwdlib.exceptions import UnknownHashError
from pwdlib.hashers.argon2 import Argon2Hasher

from app.core.config import AuthenticationSettings, get_auth_settings
from app.models.operator import OperatorRole
from app.repositories.operator_repository import (
	OperatorRepositoryError,
	get_operator_account,
	get_operator_account_by_username,
	get_operator_roles,
)

JWT_ALGORITHM: Final = "HS256"
_PASSWORD_HASHER: Final = PasswordHash((Argon2Hasher(),))

ROLE_PERMISSIONS: Final[dict[OperatorRole, frozenset[str]]] = {
	"requester": frozenset({"commands:submit"}),
	"approver": frozenset({"commands:approve"}),
	"simulator": frozenset(
		{"simulation:run", "device_state:read", "telemetry:write"}
	),
	"auditor": frozenset({"audit:read"}),
	"operator_admin": frozenset({"operators:manage"}),
}


class AuthenticationServiceError(Exception):
	def __init__(self, code: str) -> None:
		self.code = code
		super().__init__(code)


@dataclass(frozen=True)
class OperatorPrincipal:
	operator_id: UUID
	username: str
	roles: frozenset[OperatorRole]

	@property
	def permissions(self) -> frozenset[str]:
		return frozenset(
			permission
			for role in self.roles
			for permission in ROLE_PERMISSIONS[role]
		)

	def has_permission(self, permission: str) -> bool:
		return permission in self.permissions


def hash_password(password: str) -> str:
	if not isinstance(password, str) or not password:
		raise ValueError("Password must be a non-empty string.")
	return _PASSWORD_HASHER.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
	if not isinstance(password, str) or not isinstance(password_hash, str):
		return False
	try:
		return _PASSWORD_HASHER.verify(password, password_hash)
	except (TypeError, ValueError, UnknownHashError):
		return False


def _enabled_auth_settings() -> AuthenticationSettings:
	try:
		settings = get_auth_settings()
	except ValidationError as error:
		raise AuthenticationServiceError(
			"AUTHENTICATION_CONFIGURATION_INVALID"
		) from error

	if not settings.enabled:
		raise AuthenticationServiceError("AUTHENTICATION_DISABLED")
	return settings


def _required_secret(settings: AuthenticationSettings) -> str:
	if settings.jwt_signing_secret is None:
		raise AuthenticationServiceError("AUTHENTICATION_CONFIGURATION_INVALID")
	return settings.jwt_signing_secret.get_secret_value()


def authenticate_operator(username: str, password: str) -> str:
	settings = _enabled_auth_settings()
	account = get_operator_account_by_username(username)
	if (
		account is None
		or not account.is_active
		or not verify_password(password, account.password_hash)
	):
		raise AuthenticationServiceError("INVALID_CREDENTIALS")

	issued_at = datetime.now(timezone.utc)
	if settings.access_token_expiry_minutes is None:
		raise AuthenticationServiceError("AUTHENTICATION_CONFIGURATION_INVALID")
	expires_at = issued_at + timedelta(minutes=settings.access_token_expiry_minutes)
	claims = {
		"sub": str(account.operator_id),
		"iss": settings.jwt_issuer,
		"aud": settings.jwt_audience,
		"iat": issued_at,
		"exp": expires_at,
	}
	return jwt.encode(
		claims,
		_required_secret(settings),
		algorithm=JWT_ALGORITHM,
	)


def validate_access_token(token: str) -> OperatorPrincipal:
	settings = _enabled_auth_settings()
	try:
		claims = jwt.decode(
			token,
			_required_secret(settings),
			algorithms=[JWT_ALGORITHM],
			issuer=settings.jwt_issuer,
			audience=settings.jwt_audience,
			options={
				"require": ["sub", "iss", "aud", "iat", "exp"],
				"verify_signature": True,
				"verify_exp": True,
				"verify_iss": True,
				"verify_aud": True,
			},
		)
		operator_id = UUID(claims["sub"])
	except (jwt.InvalidTokenError, KeyError, TypeError, ValueError) as error:
		raise AuthenticationServiceError("INVALID_TOKEN") from error

	account = get_operator_account(operator_id)
	if account is None or not account.is_active:
		raise AuthenticationServiceError("INVALID_TOKEN")

	try:
		roles = frozenset(
			role.role_name for role in get_operator_roles(operator_id)
		)
	except OperatorRepositoryError as error:
		raise AuthenticationServiceError("INVALID_TOKEN") from error

	return OperatorPrincipal(
		operator_id=account.operator_id,
		username=account.username,
		roles=roles,
	)