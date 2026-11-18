import unittest

from pydantic import ValidationError

from app.schemas.command import CommandRequest
from app.services.decision_service import evaluate_command


class CommandDecisionTests(unittest.TestCase):
	def make_command(self, action: str) -> CommandRequest:
		return CommandRequest(
			agent_id="agent-01",
			action=action,
			target="line-01",
			parameters={},
			requested_by="operator-01",
		)

	def test_approved_read_only_action_is_allowed(self) -> None:
		decision = evaluate_command(self.make_command("inspect"))

		self.assertEqual(decision.decision, "ALLOW")
		self.assertEqual(decision.reason_code, "READ_ONLY_ACTION_APPROVED")
		self.assertTrue(decision.reason)

	def test_supported_state_changing_actions_require_review(self) -> None:
		for action in ("configure", "disable", "enable", "reset", "set", "start", "stop"):
			with self.subTest(action=action):
				decision = evaluate_command(self.make_command(action))

				self.assertEqual(decision.decision, "REVIEW")
				self.assertEqual(decision.reason_code, "STATE_CHANGE_REQUIRES_REVIEW")
				self.assertTrue(decision.reason)

	def test_unknown_and_unsupported_actions_are_denied(self) -> None:
		for action in ("actuate", "inspect_and_start", "unknown"):
			with self.subTest(action=action):
				decision = evaluate_command(self.make_command(action))

				self.assertEqual(decision.decision, "DENY")
				self.assertEqual(
					decision.reason_code,
					"UNKNOWN_OR_UNSUPPORTED_ACTION",
				)
				self.assertTrue(decision.reason)

	def test_action_matching_is_case_and_whitespace_normalized(self) -> None:
		decision = evaluate_command(self.make_command("  INSPECT  "))

		self.assertEqual(decision.decision, "ALLOW")
		self.assertEqual(decision.reason_code, "READ_ONLY_ACTION_APPROVED")

	def test_blank_action_is_rejected_by_request_schema(self) -> None:
		with self.assertRaises(ValidationError):
			self.make_command("   ")


if __name__ == "__main__":
	unittest.main()
