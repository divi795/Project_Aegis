import unittest

from app.services.motor_fsm_service import evaluate_motor_transition


class MotorStateTransitionTests(unittest.TestCase):
	def test_allowed_and_invalid_start_stop_transitions(self) -> None:
		cases = (
			(False, "START", True, "FSM_TRANSITION_ALLOWED"),
			(True, "STOP", True, "FSM_TRANSITION_ALLOWED"),
			(False, "STOP", False, "FSM_INVALID_TRANSITION"),
			(True, "START", False, "FSM_INVALID_TRANSITION"),
		)
		for motor_running, action, allowed, reason_code in cases:
			with self.subTest(motor_running=motor_running, action=action):
				decision = evaluate_motor_transition(motor_running, action)

				self.assertEqual(decision.allowed, allowed)
				self.assertEqual(decision.reason_code, reason_code)

	def test_approved_control_actions_are_allowed_in_either_state(self) -> None:
		for action in ("reset", "set", "configure", "enable", "disable"):
			for motor_running in (False, True):
				with self.subTest(action=action, motor_running=motor_running):
					decision = evaluate_motor_transition(motor_running, action)

					self.assertTrue(decision.allowed)
					self.assertEqual(decision.reason_code, "FSM_TRANSITION_ALLOWED")

	def test_unsupported_action_is_blocked(self) -> None:
		decision = evaluate_motor_transition(False, "override_power_grid")

		self.assertFalse(decision.allowed)
		self.assertEqual(decision.reason_code, "FSM_UNSUPPORTED_ACTION")

	def test_action_matching_is_case_and_whitespace_normalized(self) -> None:
		decision = evaluate_motor_transition(False, "  start  ")

		self.assertTrue(decision.allowed)
		self.assertEqual(decision.reason_code, "FSM_TRANSITION_ALLOWED")


if __name__ == "__main__":
	unittest.main()
