import pytest
from pydantic import ValidationError

from backend.core.config import Settings


def test_domain_settings_keep_existing_environment_names_and_precedence(tmp_path, monkeypatch):
    configuration = tmp_path / ".env"
    configuration.write_text(
        "LLM_MODEL=file-model\n"
        "EMBEDDING_DIMENSIONS=7\n"
        'ALLOWED_ORIGINS=["http://example.test"]\n'
        "REMOTE_CONNECT_WEB_URL=http://example.test\n"
        "SEED_TEACHER_PASSWORD=file-teacher-password\n"
        "SEED_STUDENT_PASSWORD=file-student-password\n"
    )
    monkeypatch.setenv("LLM_MODEL", "environment-model")
    settings = Settings(_env_file=configuration)
    assert settings.llm_model == "environment-model"
    assert settings.embedding_dimensions == 7
    assert settings.allowed_origins == ["http://example.test"]
    assert settings.remote_connect_web_url == "http://example.test"
    assert settings.seed_teacher_password.get_secret_value() == "file-teacher-password"
    assert settings.seed_student_password.get_secret_value() == "file-student-password"
    assert "|7|" in settings.index_identity


@pytest.mark.parametrize('values', [
    {'admin_api_key': 'short'},
    {'admin_api_key': 'x' * 32, 'agent_api_key': 'x' * 32},
    {'chunk_size': 100, 'chunk_overlap': 100},
    {'embedding_dimensions': 2001},
])
def test_domain_validation_remains_enforced(values):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **values)


def test_watchdog_limits_and_models_are_configurable(monkeypatch):
    monkeypatch.setenv('WATCHDOG_TRIAGE_MODEL', 'cheap-model')
    monkeypatch.setenv('WATCHDOG_VERIFICATION_MODEL', 'verify-model')
    monkeypatch.setenv('WATCHDOG_COOLDOWN_SECONDS', '17.5')
    monkeypatch.setenv('WATCHDOG_MAX_PENDING', '12')
    monkeypatch.setenv('WATCHDOG_TIMEOUT_SECONDS', '9')
    settings = Settings(_env_file=None)
    assert settings.watchdog_triage_model == 'cheap-model'
    assert settings.watchdog_verification_model == 'verify-model'
    assert settings.watchdog_cooldown_seconds == 17.5
    assert settings.watchdog_max_pending == 12
    assert settings.watchdog_timeout_seconds == 9
