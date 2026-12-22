"""Тесты без сети: настоящие API здесь не вызываются."""

import pytest
import voyageai.error
from typer.testing import CliRunner

from clear2run import doctor
from clear2run.cli import app
from clear2run.config import Settings


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch, tmp_path):
    """Прячем настоящие ключи и .env разработчика."""
    for name in ("ANTHROPIC_API_KEY", "VOYAGE_API_KEY", "QDRANT_URL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(tmp_path)


def test_empty_key_in_env_file_counts_as_missing(tmp_path):
    (tmp_path / ".env").write_text("ANTHROPIC_API_KEY=\nVOYAGE_API_KEY=pa-test\n")
    settings = Settings()
    assert settings.anthropic_api_key is None
    assert settings.voyage_api_key.get_secret_value() == "pa-test"


def test_key_is_hidden_when_settings_are_printed():
    assert "sk-secret" not in repr(Settings(anthropic_api_key="sk-secret"))


def test_one_failed_check_does_not_stop_the_others(monkeypatch):
    def broken(settings):
        raise voyageai.error.AuthenticationError("bad key")

    monkeypatch.setattr(doctor, "CHECKS", [("A", broken), ("B", lambda settings: "fine")])
    first, second = doctor.run_checks(Settings())
    assert not first.ok and "ключ не принят" in first.detail
    assert second.ok and second.detail == "fine"


@pytest.mark.parametrize(("fails", "exit_code"), [(False, 0), (True, 1)])
def test_doctor_exit_code(monkeypatch, fails, exit_code):
    def check(settings):
        if fails:
            raise ValueError("нет ключа")
        return "fine"

    monkeypatch.setattr(doctor, "CHECKS", [("A", check)])
    assert CliRunner().invoke(app, ["doctor"]).exit_code == exit_code
