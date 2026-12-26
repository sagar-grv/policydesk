"""Create the schema and load demo data. Safe to run more than once."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import psycopg

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    url = os.environ.get("DATABASE_URL", "postgresql://helpdesk:helpdesk@localhost:5432/helpdesk")
    with psycopg.connect(url, autocommit=True) as conn:
        for name in ("schema.sql", "seed.sql"):
            sql = (ROOT / "db" / name).read_text(encoding="utf-8")
            with conn.cursor() as cur:
                cur.execute(sql)
            print(f"applied db/{name}")
    print("database ready")
    return 0


if __name__ == "__main__":
    sys.exit(main())
