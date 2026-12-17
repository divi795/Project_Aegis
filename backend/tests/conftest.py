from pathlib import Path

import pytest


@pytest.fixture()
def isolated_aegis_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
	"""Provide an isolated SQLite DB, safety envelope, and JWT auth config for pytest tests."""
	db_path = tmp_path / "aegis_test.sqlite3"
	monkeypatch.setenv("AEGIS_DATABASE_PATH", str(db_path))
	monkeypatch.setenv("AEGIS_SAFETY_MINIMUM_OPERATING_TEMPERATURE_C", "0")
	monkeypatch.setenv("AEGIS_SAFETY_MAXIMUM_OPERATING_TEMPERATURE_C", "85")
	monkeypatch.setenv("AEGIS_SAFETY_MAXIMUM_STATE_AGE_SECONDS", "120")
	monkeypatch.setenv("AEGIS_AUTH_ENABLED", "true")
	monkeypatch.setenv(
		"AEGIS_AUTH_JWT_SIGNING_SECRET",
		"pytest-signing-secret-that-is-at-least-32-characters",
	)
	monkeypatch.setenv("AEGIS_AUTH_JWT_ISSUER", "project-aegis-pytest")
	monkeypatch.setenv("AEGIS_AUTH_JWT_AUDIENCE", "project-aegis-pytest-client")
	monkeypatch.setenv("AEGIS_AUTH_ACCESS_TOKEN_EXPIRY_MINUTES", "15")
	return db_path
