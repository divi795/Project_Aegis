from app.schemas.command import CommandDecision

READ_ONLY_ACTIONS = frozenset({"inspect"})
STATE_CHANGING_ACTIONS = frozenset(
	{"configure", "disable", "enable", "reset", "set", "start", "stop"}
)


def decide_action(action: str) -> CommandDecision:
	normalized_action = action.strip().casefold()

	if normalized_action in READ_ONLY_ACTIONS:
		return CommandDecision(
			decision="ALLOW",
			reason_code="READ_ONLY_ACTION_APPROVED",
			reason=(
				"The action is explicitly approved as read-only; this classification "
				"does not validate physical safety."
			),
		)

	if normalized_action in STATE_CHANGING_ACTIONS:
		return CommandDecision(
			decision="REVIEW",
			reason_code="STATE_CHANGE_REQUIRES_REVIEW",
			reason="The supported state-changing action requires human review.",
		)

	return CommandDecision(
		decision="DENY",
		reason_code="UNKNOWN_OR_UNSUPPORTED_ACTION",
		reason="The action is not in the explicitly supported action set.",
	)
