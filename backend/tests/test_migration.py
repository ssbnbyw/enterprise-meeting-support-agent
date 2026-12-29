from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import Session

from app.services.demo_seed import seed_demo_data


def test_initial_migration_creates_schema_and_accepts_seed(tmp_path: Path) -> None:
    database_path = tmp_path / "migration.db"
    backend_root = Path(__file__).resolve().parents[1]
    config = Config(str(backend_root / "alembic.ini"))
    config.set_main_option("script_location", str(backend_root / "migrations"))
    config.set_main_option("sqlalchemy.url", f"sqlite:///{database_path.as_posix()}")

    command.upgrade(config, "head")
    command.check(config)

    engine = create_engine(f"sqlite:///{database_path.as_posix()}")
    table_names = set(inspect(engine).get_table_names())
    assert {
        "tenants",
        "members",
        "meetings",
        "meeting_participants",
        "recording_assets",
        "tickets",
        "agent_runs",
        "approval_requests",
        "audit_events",
    }.issubset(table_names)

    with Session(engine) as session:
        counts = seed_demo_data(session)
        assert counts["tickets"] == 6

