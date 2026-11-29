import argparse
import json
from pathlib import Path

from backend.core.config import Settings
from backend.db.database import Database
from backend.seeder import SeedData, SeedService


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed backend data from a JSON file")
    parser.add_argument(
        "file",
        nargs="?",
        type=Path,
        default=Path("examples/seed.json"),
    )
    parser.add_argument(
        "--index-timeout",
        type=float,
        default=120,
        help="Seconds to wait for seeded materials to become searchable",
    )
    args = parser.parse_args()
    seed_file = args.file.resolve()
    data = SeedData.model_validate(json.loads(seed_file.read_text(encoding="utf-8")))
    settings = Settings()
    database = Database(settings)
    database.open()
    try:
        result = SeedService(database, settings).apply(
            data,
            seed_file.parent,
            index_timeout_seconds=args.index_timeout,
        )
    finally:
        database.pool.close()
    print(
        "Seeded "
        f"{result.users} users, {result.subjects} subjects, "
        f"{result.memberships} memberships, {result.materials} materials, "
        f"and {result.questions} questions."
    )


if __name__ == "__main__":
    main()
