import unittest
from datetime import datetime, timedelta, timezone

from pydantic import ValidationError

from app.schemas.device_state import DeviceState


class DeviceStateTests(unittest.TestCase):
	def make_state(self, **overrides: object) -> DeviceState:
		data: dict[str, object] = {
			"device_id": "device-01",
			"connected": True,
			"temperature": 23.5,
			"motor_running": False,
			"emergency_stop": False,
			"timestamp": datetime(2026, 11, 11, 12, 0, tzinfo=timezone.utc),
		}
		data.update(overrides)
		return DeviceState.model_validate(data)

	def test_valid_device_state_is_typed(self) -> None:
		state = self.make_state()

		self.assertEqual(state.device_id, "device-01")
		self.assertIs(state.connected, True)
		self.assertEqual(state.temperature, 23.5)
		self.assertIs(state.motor_running, False)
		self.assertIs(state.emergency_stop, False)
		self.assertEqual(state.timestamp.utcoffset(), timedelta(0))

	def test_temperature_range_boundaries_are_valid(self) -> None:
		for temperature in (-40.0, 150.0):
			with self.subTest(temperature=temperature):
				state = self.make_state(temperature=temperature)
				self.assertEqual(state.temperature, temperature)

	def test_temperature_outside_range_and_non_finite_values_are_rejected(self) -> None:
		for temperature in (-40.1, 150.1, float("nan"), float("inf")):
			with self.subTest(temperature=temperature):
				with self.assertRaises(ValidationError):
					self.make_state(temperature=temperature)

	def test_invalid_field_types_are_rejected(self) -> None:
		invalid_values: tuple[tuple[str, object], ...] = (
			("device_id", 42),
			("connected", "true"),
			("temperature", "23.5"),
			("motor_running", 1),
			("emergency_stop", 0),
		)
		for field, value in invalid_values:
			with self.subTest(field=field, value=value):
				with self.assertRaises(ValidationError):
					self.make_state(**{field: value})

	def test_blank_device_id_and_naive_timestamp_are_rejected(self) -> None:
		with self.assertRaises(ValidationError):
			self.make_state(device_id="   ")
		with self.assertRaises(ValidationError):
			self.make_state(timestamp=datetime(2026, 11, 11, 12, 0))

	def test_offset_timestamp_is_normalized_to_utc(self) -> None:
		state = self.make_state(
			timestamp=datetime(2026, 11, 11, 14, 0, tzinfo=timezone(timedelta(hours=2)))
		)

		self.assertEqual(state.timestamp.hour, 12)
		self.assertEqual(state.timestamp.utcoffset(), timedelta(0))

	def test_extra_fields_are_rejected(self) -> None:
		with self.assertRaises(ValidationError):
			self.make_state(unexpected="value")


if __name__ == "__main__":
	unittest.main()
