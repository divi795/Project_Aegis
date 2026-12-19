from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.deps import require_permission
from app.repositories.operator_device_repository import (
	OperatorDeviceRepositoryError,
	assign_device_to_operator,
	get_operator_device_assignments,
	revoke_device_from_operator,
)
from app.repositories.operator_repository import (
	OperatorRepositoryError,
	create_operator_account,
	get_operator_account,
	get_operator_roles,
	list_operator_accounts,
	set_operator_active,
)
from app.schemas.operator import (
	OperatorCreateRequest,
	OperatorDeviceAssignRequest,
	OperatorResponse,
	OperatorStatusUpdateRequest,
)
from app.services.auth_service import hash_password

router = APIRouter(
	prefix="/operators",
	tags=["operators"],
	dependencies=[Depends(require_permission("operators:manage"))],
)


def _to_response(operator_id: UUID) -> OperatorResponse:
	account = get_operator_account(operator_id)
	if account is None:
		raise HTTPException(
			status_code=status.HTTP_404_NOT_FOUND,
			detail={"code": "OPERATOR_NOT_FOUND", "message": "Operator does not exist."},
		)
	roles = [role.role_name for role in get_operator_roles(operator_id)]
	devices = [a.device_id for a in get_operator_device_assignments(operator_id)]
	return OperatorResponse(
		operator_id=account.operator_id,
		username=account.username,
		is_active=account.is_active,
		roles=roles,
		assigned_devices=devices,
		created_at=account.created_at,
		updated_at=account.updated_at,
	)


@router.get("", response_model=list[OperatorResponse])
def list_operators(
	limit: int = Query(default=100, ge=1, le=500),
	offset: int = Query(default=0, ge=0),
) -> list[OperatorResponse]:
	accounts = list_operator_accounts()
	return [_to_response(account.operator_id) for account in accounts[offset : offset + limit]]


@router.post("", response_model=OperatorResponse, status_code=status.HTTP_201_CREATED)
def create_operator(payload: OperatorCreateRequest) -> OperatorResponse:
	try:
		account = create_operator_account(
			payload.username,
			hash_password(payload.password),
			roles=tuple(payload.roles),
		)
	except OperatorRepositoryError as error:
		status_code = (
			status.HTTP_409_CONFLICT
			if error.code == "USERNAME_ALREADY_EXISTS"
			else status.HTTP_400_BAD_REQUEST
		)
		raise HTTPException(
			status_code=status_code,
			detail={"code": error.code, "message": error.code},
		) from error
	except ValueError as error:
		raise HTTPException(
			status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
			detail={"code": "INVALID_OPERATOR_INPUT", "message": str(error)},
		) from error
	return _to_response(account.operator_id)


@router.patch("/{operator_id}/status", response_model=OperatorResponse)
def update_operator_status(
	operator_id: UUID,
	payload: OperatorStatusUpdateRequest,
) -> OperatorResponse:
	try:
		set_operator_active(operator_id, payload.is_active)
	except OperatorRepositoryError as error:
		raise HTTPException(
			status_code=status.HTTP_404_NOT_FOUND,
			detail={"code": error.code, "message": "Operator does not exist."},
		) from error
	return _to_response(operator_id)


@router.post("/{operator_id}/devices", response_model=OperatorResponse)
def assign_device(
	operator_id: UUID,
	payload: OperatorDeviceAssignRequest,
) -> OperatorResponse:
	try:
		roles = {role.role_name for role in get_operator_roles(operator_id)}
	except OperatorRepositoryError as error:
		raise HTTPException(
			status_code=status.HTTP_404_NOT_FOUND,
			detail={"code": error.code, "message": "Operator does not exist."},
		) from error

	if "simulator" not in roles:
		raise HTTPException(
			status_code=status.HTTP_409_CONFLICT,
			detail={
				"code": "SIMULATOR_ROLE_REQUIRED",
				"message": "Device assignments require the 'simulator' role.",
			},
		)

	try:
		assign_device_to_operator(operator_id, payload.device_id)
	except OperatorDeviceRepositoryError as error:
		status_code = (
			status.HTTP_404_NOT_FOUND
			if error.code == "OPERATOR_NOT_FOUND"
			else status.HTTP_422_UNPROCESSABLE_CONTENT
		)
		raise HTTPException(
			status_code=status_code,
			detail={"code": error.code, "message": error.code},
		) from error
	return _to_response(operator_id)


@router.delete("/{operator_id}/devices/{device_id}", response_model=OperatorResponse)
def revoke_device(operator_id: UUID, device_id: str) -> OperatorResponse:
	try:
		revoke_device_from_operator(operator_id, device_id)
	except OperatorDeviceRepositoryError as error:
		status_code = (
			status.HTTP_404_NOT_FOUND
			if error.code == "OPERATOR_NOT_FOUND"
			else status.HTTP_422_UNPROCESSABLE_CONTENT
		)
		raise HTTPException(
			status_code=status_code,
			detail={"code": error.code, "message": error.code},
		) from error
	return _to_response(operator_id)
