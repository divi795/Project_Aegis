from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, ValidationError, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.schemas.safety import SafetyConfiguration


class ApplicationSettings(BaseSettings):
	model_config = SettingsConfigDict(
		env_prefix="AEGIS_SAFETY_",
		env_file=".env",
		env_ignore_empty=True,
		extra="ignore",
	)

	minimum_operating_temperature_c: float | None = None
	maximum_operating_temperature_c: float | None = None
	maximum_state_age_seconds: float | None = None


class CommandSettings(BaseSettings):
	model_config = SettingsConfigDict(
		env_prefix="AEGIS_COMMAND_",
		env_file=".env",
		env_ignore_empty=True,
		extra="ignore",
	)

	review_expiry_seconds: float = Field(default=900.0, gt=0)


class AuthenticationSettings(BaseSettings):
	model_config = SettingsConfigDict(
		env_prefix="AEGIS_AUTH_",
		env_file=".env",
		env_ignore_empty=True,
		extra="ignore",
	)

	enabled: bool = False
	jwt_signing_secret: SecretStr | None = None
	jwt_issuer: str | None = None
	jwt_audience: str | None = None
	access_token_expiry_minutes: int | None = Field(default=None, gt=0)

	@model_validator(mode="after")
	def validate_enabled_authentication(self) -> "AuthenticationSettings":
		if not self.enabled:
			return self

		if (
			self.jwt_signing_secret is None
			or len(self.jwt_signing_secret.get_secret_value().strip()) < 32
		):
			raise ValueError(
				"Enabled authentication requires a JWT signing secret "
				"of at least 32 characters."
			)
		if not self.jwt_issuer or not self.jwt_issuer.strip():
			raise ValueError("Enabled authentication requires a JWT issuer.")
		if not self.jwt_audience or not self.jwt_audience.strip():
			raise ValueError("Enabled authentication requires a JWT audience.")
		if self.access_token_expiry_minutes is None:
			raise ValueError(
				"Enabled authentication requires an access token expiry."
			)
		return self


class GatewaySettings(BaseSettings):
	model_config = SettingsConfigDict(
		env_prefix="AEGIS_GATEWAY_",
		env_file=".env",
		env_ignore_empty=True,
		extra="ignore",
	)

	mode: Literal["simulated", "nodemcu_http"] = "simulated"
	nodemcu_base_url: str | None = None
	nodemcu_shared_secret: SecretStr | None = None
	request_timeout_seconds: float = Field(default=3.0, gt=0)


class CorsSettings(BaseSettings):
	model_config = SettingsConfigDict(
		env_prefix="AEGIS_CORS_",
		env_file=".env",
		env_ignore_empty=True,
		extra="ignore",
	)

	allow_origins: str = (
		"http://localhost:3000,http://127.0.0.1:3000,"
		"http://localhost:5173,http://127.0.0.1:5173"
	)

	@property
	def origins_list(self) -> list[str]:
		return [origin.strip() for origin in self.allow_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> ApplicationSettings:
	return ApplicationSettings()


@lru_cache
def get_command_settings() -> CommandSettings:
	return CommandSettings()


@lru_cache
def get_auth_settings() -> AuthenticationSettings:
	return AuthenticationSettings()


@lru_cache
def get_gateway_settings() -> GatewaySettings:
	return GatewaySettings()


@lru_cache
def get_cors_settings() -> CorsSettings:
	return CorsSettings()


def get_safety_configuration(
	settings: ApplicationSettings | None = None,
) -> SafetyConfiguration | None:
	try:
		application_settings = settings if settings is not None else get_settings()
		return SafetyConfiguration(
			minimum_operating_temperature_c=(
				application_settings.minimum_operating_temperature_c
			),
			maximum_operating_temperature_c=(
				application_settings.maximum_operating_temperature_c
			),
			maximum_state_age_seconds=application_settings.maximum_state_age_seconds,
		)
	except ValidationError:
		return None
