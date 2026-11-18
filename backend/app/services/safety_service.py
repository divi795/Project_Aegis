from datetime import datetime, timezone
import math

from app.schemas.device_state import DeviceState
from app.schemas.safety import SafetyConfiguration, SafetyEvaluationResult


def _unsafe(reason_code: str, reason: str) -> SafetyEvaluationResult:
	return SafetyEvaluationResult(
		status="UNSAFE",
		reason_code=reason_code,
		reason=reason,
	)


def evaluate_safety(
	device_state: DeviceState | None,
	requested_action: str | None,
	configuration: SafetyConfiguration | None,
	*,
	now: datetime | None = None,
) -> SafetyEvaluationResult:
	if device_state is None:
		return _unsafe(
			"DEVICE_STATE_MISSING",
			"A validated device state is required for safety evaluation.",
		)

	if not isinstance(requested_action, str) or not requested_action.strip():
		return _unsafe(
			"REQUESTED_ACTION_MISSING",
			"A non-empty requested action is required for safety evaluation.",
		)

	if configuration is None:
		return _unsafe(
			"SAFETY_CONFIGURATION_MISSING",
			"Operating temperature limits and maximum state age must be configured.",
		)

	minimum_temperature = configuration.minimum_operating_temperature_c
	maximum_temperature = configuration.maximum_operating_temperature_c
	maximum_age = configuration.maximum_state_age_seconds
	if minimum_temperature is None or maximum_temperature is None or maximum_age is None:
		return _unsafe(
			"SAFETY_CONFIGURATION_MISSING",
			"Both operating temperature limits and maximum state age are required.",
		)

	if (
		not math.isfinite(minimum_temperature)
		or not math.isfinite(maximum_temperature)
		or not math.isfinite(maximum_age)
		or minimum_temperature > maximum_temperature
		or maximum_age <= 0
	):
		return _unsafe(
			"SAFETY_CONFIGURATION_INVALID",
			"Safety limits must be finite, ordered, and use a positive maximum state age.",
		)

	evaluation_time = now or datetime.now(timezone.utc)
	if evaluation_time.tzinfo is None or evaluation_time.utcoffset() is None:
		return _unsafe(
			"EVALUATION_TIME_INVALID",
			"Safety evaluation time must include a timezone.",
		)
	evaluation_time = evaluation_time.astimezone(timezone.utc)

	if not device_state.connected:
		return _unsafe("DEVICE_DISCONNECTED", "The device is not connected.")

	if device_state.emergency_stop:
		return _unsafe("EMERGENCY_STOP_ACTIVE", "The device emergency stop is active.")

	if not minimum_temperature <= device_state.temperature <= maximum_temperature:
		return _unsafe(
			"OPERATING_TEMPERATURE_OUT_OF_RANGE",
			(
				f"Device temperature {device_state.temperature} C is outside the configured "
				f"range {minimum_temperature} C to {maximum_temperature} C."
			),
		)

	state_age = (evaluation_time - device_state.timestamp).total_seconds()
	if state_age < 0:
		return _unsafe(
			"DEVICE_STATE_TIMESTAMP_IN_FUTURE",
			"Device-state timestamp is later than the safety evaluation time.",
		)
	if state_age > maximum_age:
		return _unsafe(
			"DEVICE_STATE_STALE",
			(
				f"Device state is {state_age:.3f} seconds old, exceeding the configured "
				f"maximum of {maximum_age} seconds."
			),
		)

	return SafetyEvaluationResult(
		status="SAFE",
		reason_code="SAFETY_CHECKS_PASSED",
		reason=(
			f"Required safety checks passed for action '{requested_action.strip()}'."
		),
	)
