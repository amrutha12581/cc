"""Fresh-database coverage for the initial Alembic revision."""
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect

from app.core.config import settings


def test_initial_migration_builds_schema_on_fresh_database(tmp_path: Path, monkeypatch) -> None:
    """The first revision creates all application tables and unique indexes."""
    database_path = tmp_path / "migration-test.db"
    monkeypatch.setattr(settings, "database_url", f"sqlite:///{database_path.as_posix()}")

    config = Config("alembic.ini")
    command.upgrade(config, "head")

    engine = create_engine(f"sqlite:///{database_path.as_posix()}")
    inspector = inspect(engine)
    assert set(inspector.get_table_names()) == {
        "alembic_version",
        "attachments",
        "audit_log",
        "complaint_revisions",
        "complaints",
        "departments",
        "escalations",
        "messages",
        "notifications",
        "priority_history",
        "proctor_assignments",
        "staff_profiles",
        "status_history",
        "student_profiles",
        "users",
    }
    with engine.connect() as connection:
        index_names = {
            row[0]
            for row in connection.exec_driver_sql(
                "SELECT name FROM sqlite_master WHERE type = 'index'"
            )
        }
    assert "uq_users_login_id_case_insensitive" in index_names
    assert "uq_users_active_hod_per_department" in index_names
    assert "uq_users_single_principal" in index_names
    assert "uq_proctor_assignments_one_active_per_student" in index_names
    engine.dispose()
