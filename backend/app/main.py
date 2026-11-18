from fastapi import FastAPI

from app.api.v1.router import router as api_v1_router

app = FastAPI(
	title="Project Aegis",
	version="1.0.0",
	description="Backend API for the Project Aegis command-security prototype.",
)

app.include_router(api_v1_router)


@app.get("/health", tags=["health"])
def health_check() -> dict[str, str]:
	return {
		"status": "healthy",
		"project": "Project Aegis",
		"version": "1.0.0",
	}
