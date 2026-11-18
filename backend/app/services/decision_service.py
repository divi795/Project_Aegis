from app.policies.command_rules import decide_action
from app.schemas.command import CommandDecision, CommandRequest


def evaluate_command(command: CommandRequest) -> CommandDecision:
	return decide_action(command.action)
