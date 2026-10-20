from radar_ai.config import Settings


def test_settings_from_env(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgres://u:p@localhost:5432/db")
    monkeypatch.setenv("AGENT_MAX_STEPS", "5")

    s = Settings()

    assert s.database_url == "postgres://u:p@localhost:5432/db"
    assert s.agent_max_steps == 5
