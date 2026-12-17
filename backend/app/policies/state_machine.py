from dataclasses import dataclass
from typing import Literal

MotorTransitionReasonCode = Literal[
	"FSM_TRANSITION_ALLOWED",
	"FSM_INVALID_TRANSITION",
	"FSM_UNSUPPORTED_ACTION",
]


@dataclass(frozen=True)
class MotorTransitionDecision:
	allowed: bool
	reason_code: MotorTransitionReasonCode
	reason: str


NON_TRANSITION_CONTROL_ACTIONS = frozenset(
	{"CONFIGURE", "DISABLE", "ENABLE", "RESET", "SET"}
)
SUPPORTED_FSM_ACTIONS = frozenset({"START", "STOP"}) | NON_TRANSITION_CONTROL_ACTIONS


def evaluate_motor_transition(
	motor_running: bool,
	action: str,
) -> MotorTransitionDecision:
	"""Evaluate whether an actuator state transition is valid from the current state."""
	current_state = "RUNNING" if motor_running else "STOPPED"
	normalized_action = action.strip().upper()

	if normalized_action not in SUPPORTED_FSM_ACTIONS:
		return MotorTransitionDecision(
			allowed=False,
			reason_code="FSM_UNSUPPORTED_ACTION",
			reason=(
				f"Action '{action.strip()}' is unsupported by the motor state machine."
			),
		)

	if normalized_action in NON_TRANSITION_CONTROL_ACTIONS:
		next_state = (
			"STOPPED" if normalized_action in {"DISABLE", "RESET"} else current_state
		)
		return MotorTransitionDecision(
			allowed=True,
			reason_code="FSM_TRANSITION_ALLOWED",
			reason=(
				f"Action {normalized_action} in state {current_state} -> {next_state} is allowed."
			),
		)

	allowed = (current_state, normalized_action) in {
		("STOPPED", "START"),
		("RUNNING", "STOP"),
	}
	if not allowed:
		return MotorTransitionDecision(
			allowed=False,
			reason_code="FSM_INVALID_TRANSITION",
			reason=(
				f"Transition {current_state} + {normalized_action} is not allowed."
			),
		)

	next_state = "RUNNING" if normalized_action == "START" else "STOPPED"
	return MotorTransitionDecision(
		allowed=True,
		reason_code="FSM_TRANSITION_ALLOWED",
		reason=(
			f"Transition {current_state} + {normalized_action} -> {next_state} is allowed."
		),
	)
