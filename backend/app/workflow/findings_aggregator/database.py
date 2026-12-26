import os

import psycopg
from psycopg.types.json import Jsonb

from app.core.config import settings


CREATE_REPORT_TABLE = """
CREATE TABLE IF NOT EXISTS aggregated_rca_reports (
    incident_id TEXT PRIMARY KEY,
    report JSONB NOT NULL,
    total_tasks INTEGER NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
"""


UPSERT_REPORT = """
INSERT INTO aggregated_rca_reports (
    incident_id,
    report,
    total_tasks
)
VALUES (%s, %s, %s)

ON CONFLICT (incident_id)
DO UPDATE SET
    report = EXCLUDED.report,
    total_tasks = EXCLUDED.total_tasks,
    updated_at = NOW();
"""


def save_report(
    incident_id: str,
    report: dict
) -> None:

    database_url = os.getenv("DATABASE_URL") or settings.DATABASE_URL

    if not database_url:
        raise ValueError("DATABASE_URL is not configured")

    with psycopg.connect(database_url) as conn:

        with conn.cursor() as cursor:

            cursor.execute(CREATE_REPORT_TABLE)

            cursor.execute(
                UPSERT_REPORT,
                (
                    incident_id,
                    Jsonb(report),
                    report["total_tasks"]
                )
            )

        conn.commit()
