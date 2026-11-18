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


def evaluate_motor_transition(
	motor_running: bool,
	action: str,
) -> MotorTransitionDecision:
	current_state = "RUNNING" if motor_running else "STOPPED"
	normalized_action = action.strip().upper()

	if normalized_action not in {"START", "STOP"}:
		return MotorTransitionDecision(
			allowed=False,
			reason_code="FSM_UNSUPPORTED_ACTION",
			reason=(
				f"Action '{action.strip()}' is unsupported by the motor state machine."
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