from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class SafetyConfiguration(BaseModel):
	model_config = ConfigDict(extra="forbid", strict=True)

	minimum_operating_temperature_c: float | None = Field(
		default=None,
		allow_inf_nan=False,
	)
	maximum_operating_temperature_c: float | None = Field(
		default=None,
		allow_inf_nan=False,
	)
	maximum_state_age_seconds: float | None = Field(
		default=None,
		gt=0,
		allow_inf_nan=False,
	)


class SafetyEvaluationResult(BaseModel):
	model_config = ConfigDict(extra="forbid")

	status: Literal["SAFE", "UNSAFE"]
	reason_code: Literal[
		"DEVICE_STATE_MISSING",
		"REQUESTED_ACTION_MISSING",
		"SAFETY_CONFIGURATION_MISSING",
		"SAFETY_CONFIGURATION_INVALID",
		"EVALUATION_TIME_INVALID",
		"DEVICE_DISCONNECTED",
		"EMERGENCY_STOP_ACTIVE",
		"OPERATING_TEMPERATURE_OUT_OF_RANGE",
		"DEVICE_STATE_TIMESTAMP_IN_FUTURE",
		"DEVICE_STATE_STALE",
		"SAFETY_CHECKS_PASSED",
	]
	reason: str = Field(min_length=1)


class ExecutionEligibilityResult(BaseModel):
	model_config = ConfigDict(extra="forbid")

	status: Literal["EXECUTION_ELIGIBLE", "BLOCKED"]
	reason_code: str = Field(min_length=1)
	reason: str = Field(min_length=1)
