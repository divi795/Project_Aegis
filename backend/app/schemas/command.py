import math
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


_ALLOWED_ACTION_PARAMETERS: dict[str, frozenset[str]] = {
	"inspect": frozenset({"telemetry_points", "sample_rate_hz", "depth"}),
	"start": frozenset({"target_rpm", "acceleration_slew"}),
	"stop": frozenset({"ramp_down_mode", "brake_assist"}),
	"set": frozenset(
		{
			"max_speed_limit_rpm",
			"target_rpm",
			"thermal_cutoff_c",
			"sample_rate_hz",
			"acceleration_slew",
		}
	),
	"configure": frozenset(
		{
			"max_speed_limit_rpm",
			"target_rpm",
			"thermal_cutoff_c",
			"sample_rate_hz",
			"acceleration_slew",
		}
	),
	"reset": frozenset({"clear_faults"}),
	"enable": frozenset(),
	"disable": frozenset(),
}


class CommandRequest(BaseModel):
	model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

	agent_id: str = Field(min_length=1)
	action: str = Field(min_length=1)
	target: str = Field(min_length=1)
	parameters: dict[str, Any]
	requested_by: str = Field(min_length=1)

	@model_validator(mode="after")
	def validate_bounded_parameters(self) -> "CommandRequest":
		normalized_action = self.action.strip().casefold()
		allowed_keys = _ALLOWED_ACTION_PARAMETERS.get(normalized_action)
		if allowed_keys is not None:
			extra_keys = sorted(set(self.parameters.keys()) - allowed_keys)
			if extra_keys:
				raise ValueError(
					f"Unexpected parameter key(s) for action '{normalized_action}': "
					f"{', '.join(extra_keys)}."
				)

		bounded_numeric_rules = {
			"target_rpm": (0.0, 10000.0),
			"max_speed_limit_rpm": (0.0, 10000.0),
			"acceleration_slew": (0.0, 5000.0),
			"thermal_cutoff_c": (-40.0, 150.0),
			"sample_rate_hz": (0.1, 1000.0),
		}
		for key, (low, high) in bounded_numeric_rules.items():
			if key in self.parameters:
				value = self.parameters[key]
				if (
					isinstance(value, bool)
					or not isinstance(value, (int, float))
					or not math.isfinite(float(value))
					or not (low <= float(value) <= high)
				):
					raise ValueError(
						f"Parameter '{key}' must be a finite number between {low} and {high}."
					)

		if "depth" in self.parameters:
			depth = self.parameters["depth"]
			if isinstance(depth, bool) or not isinstance(depth, int) or depth < 1 or depth > 100:
				raise ValueError("Parameter 'depth' must be an integer between 1 and 100.")
		for bool_key in ("clear_faults", "brake_assist"):
			if bool_key in self.parameters and not isinstance(self.parameters[bool_key], bool):
				raise ValueError(f"Parameter '{bool_key}' must be a boolean.")
		if "ramp_down_mode" in self.parameters:
			mode = self.parameters["ramp_down_mode"]
			if not isinstance(mode, str) or not mode.strip():
				raise ValueError("Parameter 'ramp_down_mode' must be a non-empty string.")
		if "telemetry_points" in self.parameters:
			points = self.parameters["telemetry_points"]
			if (
				not isinstance(points, list)
				or not all(isinstance(item, str) and item.strip() for item in points)
			):
				raise ValueError(
					"Parameter 'telemetry_points' must be a list of non-empty strings."
				)
		return self


class CommandDecision(BaseModel):
	decision: Literal["ALLOW", "DENY", "REVIEW"]
	reason_code: Literal[
		"READ_ONLY_ACTION_APPROVED",
		"STATE_CHANGE_REQUIRES_REVIEW",
		"UNKNOWN_OR_UNSUPPORTED_ACTION",
	]
	reason: str = Field(min_length=1)


class CommandReceivedResponse(BaseModel):
	command_id: UUID
	status: Literal["RECEIVED"]
	message: str
	decision: Literal["ALLOW", "DENY", "REVIEW"]
	reason_code: str
	reason: str


class CommandSummaryResponse(BaseModel):
	command_id: UUID
	status: Literal["ALLOW", "DENY", "REVIEW", "APPROVED", "REJECTED"]
	action: str
	target: str
	agent_id: str | None = None
	requested_by: str | None = None
	parameters: dict[str, Any] = Field(default_factory=dict)
	reason_code: str | None = None
	reason: str | None = None
	created_at: datetime | None = None
	expires_at: datetime | None = None
	approval_decision: Literal["APPROVE", "REJECT"] | None = None
	approval_operator_id: str | None = None
	approval_reason: str | None = None
	decided_at: datetime | None = None
	simulation_status: Literal["SIMULATED"] | None = None
	simulated_at: datetime | None = None
	execution_status: Literal["EXECUTED", "FAILED"] | None = None
	execution_gateway_mode: str | None = None
	executed_at: datetime | None = None
