import json
import os
from pathlib import Path

from dotenv import load_dotenv

from app.db.session import make_engine, make_session_factory
from app.providers.settings import ModelSettings, build_model_provider
from app.retrieval.corpus import PUBLIC_RULE_SUMMARIES, SOURCE_VERSION
from app.retrieval.indexer import ingest_documents
from app.services.demo_seed import seed_demo_data

load_dotenv(Path(__file__).resolve().parents[2] / ".env")


def main() -> None:
    database_url = os.getenv(
        "DATABASE_URL",
        "postgresql+psycopg://meeting_agent:meeting_agent@localhost:5432/meeting_agent",
    )
    engine = make_engine(database_url)
    session_factory = make_session_factory(engine)
    model_provider = build_model_provider(ModelSettings.from_environment())
    try:
        with session_factory() as session, session.begin():
            counts = seed_demo_data(session)
            counts["knowledge_chunks"] = ingest_documents(
                session,
                PUBLIC_RULE_SUMMARIES,
                model_provider,
                source_version=SOURCE_VERSION,
            )
        print(json.dumps(counts, ensure_ascii=False, indent=2))
    finally:
        if hasattr(model_provider, "close"):
            model_provider.close()


if __name__ == "__main__":
    main()

