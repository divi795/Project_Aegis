from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm

from app.api.deps import CurrentOperator
from app.schemas.auth import AccessTokenResponse, CurrentOperatorResponse
from app.services.auth_service import (
	AuthenticationServiceError,
	authenticate_operator,
)

router = APIRouter(prefix="/auth", tags=["authentication"])


@router.post("/token", response_model=AccessTokenResponse)
def issue_token(
	form_data: OAuth2PasswordRequestForm = Depends(),
) -> AccessTokenResponse:
	try:
		token = authenticate_operator(form_data.username, form_data.password)
	except AuthenticationServiceError as error:
		if error.code == "INVALID_CREDENTIALS":
			raise HTTPException(
				status_code=status.HTTP_401_UNAUTHORIZED,
				detail="Incorrect username or password.",
				headers={"WWW-Authenticate": "Bearer"},
			) from error
		if error.code in {
			"AUTHENTICATION_DISABLED",
			"AUTHENTICATION_CONFIGURATION_INVALID",
		}:
			raise HTTPException(
				status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
				detail="Authentication is unavailable.",
			) from error
		raise HTTPException(
				status_code=status.HTTP_401_UNAUTHORIZED,
				detail="Incorrect username or password.",
				headers={"WWW-Authenticate": "Bearer"},
			) from error
	return AccessTokenResponse(access_token=token, token_type="bearer")


@router.get("/me", response_model=CurrentOperatorResponse)
def read_current_operator(operator: CurrentOperator) -> CurrentOperatorResponse:
	return CurrentOperatorResponse(
		operator_id=operator.operator_id,
		username=operator.username,
		is_active=True,
		roles=sorted(operator.roles),
	)