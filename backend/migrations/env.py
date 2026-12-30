import os
from pathlib import Path
from logging.config import fileConfig

from alembic import context
from dotenv import load_dotenv
from sqlalchemy import engine_from_config, pool

import app.models  # noqa: F401 - register model metadata.
from app.db.base import Base

load_dotenv(Path(__file__).resolve().parents[1] / ".env")
config = context.config
database_url = os.getenv("DATABASE_URL")
# 仅当调用方没有显式指定非默认 sqlalchemy.url 时，才用 .env 的 DATABASE_URL 覆盖；
# 这样测试传入临时库地址时不会被本地 backend/.env 劫持。
if database_url and config.get_main_option("sqlalchemy.url") in (None, "", "sqlite:///./dev.db"):
    config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()

