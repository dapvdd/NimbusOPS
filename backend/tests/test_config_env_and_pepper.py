"""Regression tests: backend/.env loading by path + pepper validation.

Running an entry point from the repo root (e.g.
``python -m backend.scripts.create_operator``) used to miss backend/.env
because env_file was resolved relative to the cwd, and the placeholder
pepper from backend/.env.example used to pass startup validation because
only its length was checked.
"""

from __future__ import annotations

import os

import pytest

STRONG_PEPPER = "0123456789abcdef" * 4  # hex-like, passes secret_entropy_ok


def _clear_nimbusops_env(monkeypatch):
    for key in list(os.environ):
        if key.startswith("NIMBUSOPS_"):
            monkeypatch.delenv(key, raising=False)


def _use_env_files(monkeypatch, backend_env_file):
    from backend.app.core.config import Settings

    monkeypatch.setitem(
        Settings.model_config, "env_file", (backend_env_file, ".env")
    )
    return Settings


def test_default_env_file_points_at_backend_env():
    from backend.app.core.config import BACKEND_ENV_FILE, Settings

    env_file = Settings.model_config["env_file"]
    assert env_file[0] == BACKEND_ENV_FILE
    assert BACKEND_ENV_FILE.name == ".env"
    assert BACKEND_ENV_FILE.parent.name == "backend"
    assert env_file[1] == ".env"  # cwd .env still honored (overrides)


def test_backend_env_read_when_cwd_is_elsewhere(tmp_path, monkeypatch):
    backend_dir = tmp_path / "backend"
    backend_dir.mkdir()
    (backend_dir / ".env").write_text(
        "NIMBUSOPS_ENROLLMENT_MODE=bootstrap\n"
        f"NIMBUSOPS_TOKEN_PEPPER={STRONG_PEPPER}\n"
        "NIMBUSOPS_STALE_THRESHOLD_SECONDS=123\n"
    )
    elsewhere = tmp_path / "repo-root"
    elsewhere.mkdir()

    _clear_nimbusops_env(monkeypatch)
    Settings = _use_env_files(monkeypatch, backend_dir / ".env")
    monkeypatch.chdir(elsewhere)

    settings = Settings()
    assert settings.token_pepper == STRONG_PEPPER
    assert settings.stale_threshold_seconds == 123


def test_cwd_env_overrides_backend_env_and_real_env_wins(tmp_path, monkeypatch):
    backend_dir = tmp_path / "backend"
    backend_dir.mkdir()
    (backend_dir / ".env").write_text(
        "NIMBUSOPS_ENROLLMENT_MODE=bootstrap\n"
        f"NIMBUSOPS_TOKEN_PEPPER={STRONG_PEPPER}\n"
        "NIMBUSOPS_STALE_THRESHOLD_SECONDS=111\n"
    )
    workdir = tmp_path / "workdir"
    workdir.mkdir()
    (workdir / ".env").write_text("NIMBUSOPS_STALE_THRESHOLD_SECONDS=222\n")

    _clear_nimbusops_env(monkeypatch)
    Settings = _use_env_files(monkeypatch, backend_dir / ".env")
    monkeypatch.chdir(workdir)

    settings = Settings()
    assert settings.token_pepper == STRONG_PEPPER  # from backend/.env
    assert settings.stale_threshold_seconds == 222  # cwd .env overrides

    monkeypatch.setenv("NIMBUSOPS_STALE_THRESHOLD_SECONDS", "333")
    assert Settings().stale_threshold_seconds == 333  # real env wins


def test_missing_env_files_do_not_error(tmp_path, monkeypatch):
    # Pure environment-variable deployment: neither file exists.
    _clear_nimbusops_env(monkeypatch)
    Settings = _use_env_files(monkeypatch, tmp_path / "backend" / ".env")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("NIMBUSOPS_ENROLLMENT_MODE", "bootstrap")
    monkeypatch.setenv("NIMBUSOPS_TOKEN_PEPPER", STRONG_PEPPER)

    assert Settings().token_pepper == STRONG_PEPPER


@pytest.mark.parametrize(
    "pepper",
    [
        "replace-with-at-least-32-random-characters",  # backend/.env.example
        "change-me-to-a-long-random-secret-value-123",
        "replace_with_your_own_random_secret_123456",
        "<random 32+ chars>",
    ],
)
def test_placeholder_pepper_rejected(pepper):
    from backend.app.core.config import Settings

    with pytest.raises(Exception, match="NIMBUSOPS_TOKEN_PEPPER.*placeholder"):
        Settings(_env_file=None, enrollment_mode="bootstrap", token_pepper=pepper)


def test_placeholder_pepper_rejected_in_legacy_mode_too():
    # A set pepper is used for token hashing in legacy mode as well, so a
    # known placeholder must never be accepted there either.
    from backend.app.core.config import Settings

    with pytest.raises(Exception, match="placeholder"):
        Settings(
            _env_file=None,
            enrollment_mode="legacy",
            enrollment_token=STRONG_PEPPER,
            token_pepper="replace-with-at-least-32-random-characters",
        )


@pytest.mark.parametrize("pepper", ["a" * 64, "x" * 40, "passwordpasswordpasswordpassword12"])
def test_weak_pepper_rejected_in_bootstrap_mode(pepper):
    from backend.app.core.config import Settings

    with pytest.raises(Exception, match="NIMBUSOPS_TOKEN_PEPPER is too weak"):
        Settings(_env_file=None, enrollment_mode="bootstrap", token_pepper=pepper)


def test_strong_random_pepper_accepted():
    from backend.app.core.config import Settings

    settings = Settings(
        _env_file=None, enrollment_mode="bootstrap", token_pepper=STRONG_PEPPER
    )
    assert settings.token_pepper == STRONG_PEPPER
