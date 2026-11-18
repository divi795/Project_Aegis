import unittest
from datetime import datetime, timedelta, timezone

from app.schemas.device_state import DeviceState
from app.schemas.safety import SafetyConfiguration
from app.services.safety_service import evaluate_safety


class SafetyServiceTests(unittest.TestCase):
	EVALUATION_TIME = datetime(2026, 11, 11, 12, 0, tzinfo=timezone.utc)

	def make_state(self, **overrides: object) -> DeviceState:
		data: dict[str, object] = {
			"device_id": "device-01",
			"connected": True,
			"temperature": 40.0,
			"motor_running": False,
			"emergency_stop": False,
			"timestamp": self.EVALUATION_TIME,
		}
		data.update(overrides)
		return DeviceState.model_validate(data)

	def make_configuration(self, **overrides: object) -> SafetyConfiguration:
		data: dict[str, object] = {
			"minimum_operating_temperature_c": 10.0,
			"maximum_operating_temperature_c": 80.0,
			"maximum_state_age_seconds": 30.0,
		}
		data.update(overrides)
		return SafetyConfiguration.model_validate(data)

	def evaluate(
		self,
		device_state: DeviceState | None = None,
		requested_action: str | None = "start",
		configuration: SafetyConfiguration | None = None,
		*,
		now: datetime | None = None,
	):
		return evaluate_safety(
			self.make_state() if device_state is None else device_state,
			requested_action,
			self.make_configuration() if configuration is None else configuration,
			now=self.EVALUATION_TIME if now is None else now,
		)

	def test_fresh_connected_state_within_configured_limits_is_safe(self) -> None:
		result = self.evaluate()

		self.assertEqual(result.status, "SAFE")
		self.assertEqual(result.reason_code, "SAFETY_CHECKS_PASSED")
		self.assertIn("start", result.reason)

	def test_disconnected_device_is_unsafe(self) -> None:
		result = self.evaluate(device_state=self.make_state(connected=False))

		self.assertEqual(result.status, "UNSAFE")
		self.assertEqual(result.reason_code, "DEVICE_DISCONNECTED")

	def test_active_emergency_stop_is_unsafe(self) -> None:
		result = self.evaluate(device_state=self.make_state(emergency_stop=True))

		self.assertEqual(result.status, "UNSAFE")
		self.assertEqual(result.reason_code, "EMERGENCY_STOP_ACTIVE")

	def test_temperature_outside_configured_limits_is_unsafe(self) -> None:
		for temperature in (9.9, 80.1):
			with self.subTest(temperature=temperature):
				result = self.evaluate(device_state=self.make_state(temperature=temperature))
				self.assertEqual(result.status, "UNSAFE")
				self.assertEqual(
					result.reason_code,
					"OPERATING_TEMPERATURE_OUT_OF_RANGE",
				)

	def test_stale_state_is_unsafe_and_freshness_boundary_is_safe(self) -> None:
		stale_state = self.make_state(
			timestamp=self.EVALUATION_TIME - timedelta(seconds=30.1)
		)
		stale_result = self.evaluate(
			device_state=stale_state,
			configuration=self.make_configuration(maximum_state_age_seconds=30.0),
		)
		boundary_state = self.make_state(
			timestamp=self.EVALUATION_TIME - timedelta(seconds=30)
		)
		boundary_result = self.evaluate(
			device_state=boundary_state,
			configuration=self.make_configuration(maximum_state_age_seconds=30.0),
		)

		self.assertEqual(stale_result.status, "UNSAFE")
		self.assertEqual(stale_result.reason_code, "DEVICE_STATE_STALE")
		self.assertEqual(boundary_result.status, "SAFE")

	def test_future_state_timestamp_is_unsafe(self) -> None:
		state = self.make_state(
			timestamp=self.EVALUATION_TIME + timedelta(seconds=1)
		)

		result = self.evaluate(device_state=state)

		self.assertEqual(result.status, "UNSAFE")
		self.assertEqual(result.reason_code, "DEVICE_STATE_TIMESTAMP_IN_FUTURE")

	def test_missing_state_action_or_configuration_fails_closed(self) -> None:
		missing_state = evaluate_safety(
			None,
			"start",
			self.make_configuration(),
			now=self.EVALUATION_TIME,
		)
		missing_action = self.evaluate(requested_action="  ")
		missing_configuration = self.evaluate(configuration=SafetyConfiguration())
		no_configuration = evaluate_safety(
			self.make_state(),
			"start",
			None,
			now=self.EVALUATION_TIME,
		)

		self.assertEqual(missing_state.reason_code, "DEVICE_STATE_MISSING")
		self.assertEqual(missing_action.reason_code, "REQUESTED_ACTION_MISSING")
		self.assertEqual(
			missing_configuration.reason_code,
			"SAFETY_CONFIGURATION_MISSING",
		)
		self.assertEqual(no_configuration.reason_code, "SAFETY_CONFIGURATION_MISSING")
		self.assertTrue(all(result.status == "UNSAFE" for result in (
			missing_state,
			missing_action,
			missing_configuration,
			no_configuration,
		)))

	def test_invalid_temperature_configuration_fails_closed(self) -> None:
		configuration = self.make_configuration(
			minimum_operating_temperature_c=90.0,
			maximum_operating_temperature_c=80.0,
		)

		result = self.evaluate(configuration=configuration)

		self.assertEqual(result.status, "UNSAFE")
		self.assertEqual(result.reason_code, "SAFETY_CONFIGURATION_INVALID")

	def test_naive_evaluation_time_fails_closed(self) -> None:
		result = self.evaluate(now=datetime(2026, 11, 11, 12, 0))

		self.assertEqual(result.status, "UNSAFE")
		self.assertEqual(result.reason_code, "EVALUATION_TIME_INVALID")


if __name__ == "__main__":
	unittest.main()
