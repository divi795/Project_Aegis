from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

OperatorRole = Literal[
	"requester",
	"approver",
	"simulator",
	"auditor",
	"operator_admin",
]


@dataclass(frozen=True)
class OperatorAccountRecord:
	operator_id: UUID
	username: str
	password_hash: str
	is_active: bool
	created_at: datetime
	updated_at: datetime


@dataclass(frozen=True)
class OperatorRoleRecord:
	operator_id: UUID
	role_name: OperatorRole