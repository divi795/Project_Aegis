from functools import lru_cache

from pydantic import Field, SecretStr, ValidationError, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.schemas.safety import SafetyConfiguration


class ApplicationSettings(BaseSettings):
	model_config = SettingsConfigDict(
		env_prefix="AEGIS_SAFETY_",
		env_ignore_empty=True,
		extra="ignore",
	)

	minimum_operating_temperature_c: float | None = None
	maximum_operating_temperature_c: float | None = None
	maximum_state_age_seconds: float | None = None


class AuthenticationSettings(BaseSettings):
	model_config = SettingsConfigDict(
		env_prefix="AEGIS_AUTH_",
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


@lru_cache
def get_settings() -> ApplicationSettings:
	return ApplicationSettings()


@lru_cache
def get_auth_settings() -> AuthenticationSettings:
	return AuthenticationSettings()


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
