import os
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from pydantic import ValidationError

from app.core.config import (
	ApplicationSettings,
	AuthenticationSettings,
	get_auth_settings,
	get_safety_configuration,
	get_settings,
)
from app.schemas.device_state import DeviceState
from app.services.safety_service import evaluate_safety


SAFETY_ENVIRONMENT = {
	"AEGIS_SAFETY_MINIMUM_OPERATING_TEMPERATURE_C": "",
	"AEGIS_SAFETY_MAXIMUM_OPERATING_TEMPERATURE_C": "",
	"AEGIS_SAFETY_MAXIMUM_STATE_AGE_SECONDS": "",
}

AUTH_ENVIRONMENT = {
	"AEGIS_AUTH_ENABLED": "",
	"AEGIS_AUTH_JWT_SIGNING_SECRET": "",
	"AEGIS_AUTH_JWT_ISSUER": "",
	"AEGIS_AUTH_JWT_AUDIENCE": "",
	"AEGIS_AUTH_ACCESS_TOKEN_EXPIRY_MINUTES": "",
}


class ApplicationSettingsTests(unittest.TestCase):
	def setUp(self) -> None:
		self._environment = patch.dict(os.environ, SAFETY_ENVIRONMENT)
		self._environment.start()
		self._auth_environment = patch.dict(os.environ, AUTH_ENVIRONMENT)
		self._auth_environment.start()
		get_settings.cache_clear()
		get_auth_settings.cache_clear()

	def tearDown(self) -> None:
		get_settings.cache_clear()
		get_auth_settings.cache_clear()
		self._auth_environment.stop()
		self._environment.stop()

	def test_environment_variables_are_loaded(self) -> None:
		values = {
			"AEGIS_SAFETY_MINIMUM_OPERATING_TEMPERATURE_C": "-10.5",
			"AEGIS_SAFETY_MAXIMUM_OPERATING_TEMPERATURE_C": "92.0",
			"AEGIS_SAFETY_MAXIMUM_STATE_AGE_SECONDS": "12.5",
		}
		with patch.dict(os.environ, values):
			get_settings.cache_clear()
			settings = get_settings()

		self.assertEqual(settings.minimum_operating_temperature_c, -10.5)
		self.assertEqual(settings.maximum_operating_temperature_c, 92.0)
		self.assertEqual(settings.maximum_state_age_seconds, 12.5)

	def test_all_safety_values_are_unset_by_default(self) -> None:
		settings = get_settings()
		configuration = get_safety_configuration(settings)

		self.assertIsNone(settings.minimum_operating_temperature_c)
		self.assertIsNone(settings.maximum_operating_temperature_c)
		self.assertIsNone(settings.maximum_state_age_seconds)
		self.assertIsNotNone(configuration)
		self.assertIsNone(configuration.minimum_operating_temperature_c)
		self.assertIsNone(configuration.maximum_operating_temperature_c)
		self.assertIsNone(configuration.maximum_state_age_seconds)

	def test_application_settings_map_to_safety_configuration(self) -> None:
		settings = ApplicationSettings(
			minimum_operating_temperature_c=5.0,
			maximum_operating_temperature_c=65.0,
			maximum_state_age_seconds=8.0,
		)

		configuration = get_safety_configuration(settings)

		self.assertIsNotNone(configuration)
		self.assertEqual(configuration.minimum_operating_temperature_c, 5.0)
		self.assertEqual(configuration.maximum_operating_temperature_c, 65.0)
		self.assertEqual(configuration.maximum_state_age_seconds, 8.0)

	def test_authentication_is_disabled_without_a_default_signing_secret(self) -> None:
		settings = get_auth_settings()

		self.assertFalse(settings.enabled)
		self.assertIsNone(settings.jwt_signing_secret)
		self.assertIsNone(settings.access_token_expiry_minutes)

	def test_authentication_settings_are_loaded_from_auth_environment(self) -> None:
		values = {
			"AEGIS_AUTH_ENABLED": "true",
			"AEGIS_AUTH_JWT_SIGNING_SECRET": "s" * 32,
			"AEGIS_AUTH_JWT_ISSUER": "project-aegis-local",
			"AEGIS_AUTH_JWT_AUDIENCE": "project-aegis-api",
			"AEGIS_AUTH_ACCESS_TOKEN_EXPIRY_MINUTES": "20",
		}
		with patch.dict(os.environ, values):
			get_auth_settings.cache_clear()
			settings = get_auth_settings()

		self.assertTrue(settings.enabled)
		self.assertEqual(settings.jwt_signing_secret.get_secret_value(), "s" * 32)
		self.assertEqual(settings.jwt_issuer, "project-aegis-local")
		self.assertEqual(settings.jwt_audience, "project-aegis-api")
		self.assertEqual(settings.access_token_expiry_minutes, 20)

	def test_enabled_authentication_requires_complete_valid_configuration(self) -> None:
		valid_values = {
			"AEGIS_AUTH_ENABLED": "true",
			"AEGIS_AUTH_JWT_SIGNING_SECRET": "s" * 32,
			"AEGIS_AUTH_JWT_ISSUER": "project-aegis-local",
			"AEGIS_AUTH_JWT_AUDIENCE": "project-aegis-api",
			"AEGIS_AUTH_ACCESS_TOKEN_EXPIRY_MINUTES": "15",
		}
		for variable in (
			"AEGIS_AUTH_JWT_SIGNING_SECRET",
			"AEGIS_AUTH_JWT_ISSUER",
			"AEGIS_AUTH_JWT_AUDIENCE",
			"AEGIS_AUTH_ACCESS_TOKEN_EXPIRY_MINUTES",
		):
			with self.subTest(variable=variable):
				values = {**valid_values, variable: ""}
				with patch.dict(os.environ, values):
					get_auth_settings.cache_clear()
					with self.assertRaises(ValidationError):
						get_auth_settings()

		for values in (
			{**valid_values, "AEGIS_AUTH_JWT_SIGNING_SECRET": "short"},
			{**valid_values, "AEGIS_AUTH_JWT_SIGNING_SECRET": " " * 32},
			{**valid_values, "AEGIS_AUTH_ACCESS_TOKEN_EXPIRY_MINUTES": "0"},
			{**valid_values, "AEGIS_AUTH_ACCESS_TOKEN_EXPIRY_MINUTES": "invalid"},
		):
			with self.subTest(values=values):
				with patch.dict(os.environ, values):
					get_auth_settings.cache_clear()
					with self.assertRaises(ValidationError):
						get_auth_settings()

	def test_authentication_settings_can_be_constructed_explicitly(self) -> None:
		settings = AuthenticationSettings(
			enabled=True,
			jwt_signing_secret="s" * 32,
			jwt_issuer="project-aegis-local",
			jwt_audience="project-aegis-api",
			access_token_expiry_minutes=10,
		)

		self.assertEqual(settings.access_token_expiry_minutes, 10)

	def test_inverted_temperature_limits_fail_closed(self) -> None:
		settings = ApplicationSettings(
			minimum_operating_temperature_c=90.0,
			maximum_operating_temperature_c=80.0,
			maximum_state_age_seconds=30.0,
		)
		configuration = get_safety_configuration(settings)
		device_state = DeviceState(
			device_id="device-01",
			connected=True,
			temperature=50.0,
			motor_running=False,
			emergency_stop=False,
			timestamp=datetime(2026, 11, 11, 12, 0, tzinfo=timezone.utc),
		)

		result = evaluate_safety(
			device_state,
			"inspect",
			configuration,
			now=datetime(2026, 11, 11, 12, 0, tzinfo=timezone.utc),
		)

		self.assertEqual(result.status, "UNSAFE")
		self.assertEqual(result.reason_code, "SAFETY_CONFIGURATION_INVALID")

	def test_nonpositive_age_or_unparseable_environment_fails_closed(self) -> None:
		invalid_age_settings = ApplicationSettings(
			minimum_operating_temperature_c=0.0,
			maximum_operating_temperature_c=100.0,
			maximum_state_age_seconds=0.0,
		)
		self.assertIsNone(get_safety_configuration(invalid_age_settings))

		with patch.dict(
			os.environ,
			{"AEGIS_SAFETY_MAXIMUM_STATE_AGE_SECONDS": "not-a-number"},
		):
			get_settings.cache_clear()
			configuration = get_safety_configuration()

		self.assertIsNone(configuration)


if __name__ == "__main__":
	unittest.main()
