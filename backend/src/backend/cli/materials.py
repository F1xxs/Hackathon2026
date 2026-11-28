"""Explicit legacy subject binding and recovery of private derived files."""

import argparse
import time
from uuid import UUID

from backend.core.config import Settings
from backend.db.database import Database
from backend.services.rendering import render
from backend.services.storage import remove_material_files


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    bind = sub.add_parser("assign-subject")
    bind.add_argument("material_id", type=UUID)
    bind.add_argument("subject_id")
    regenerate = sub.add_parser("regenerate")
    regenerate.add_argument("material_id", type=UUID)
    sub.add_parser("cleanup")
    args = parser.parse_args()
    settings = Settings()
    database = Database(settings)
    database.open()
    try:
        with database.connection() as conn:
            if args.command == "assign-subject":
                subject = conn.execute(
                    "SELECT * FROM subjects WHERE id=%s", (args.subject_id,)
                ).fetchone()
                material = conn.execute(
                    "SELECT * FROM documents WHERE id=%s FOR UPDATE",
                    (args.material_id,),
                ).fetchone()
                if not subject or not material or material["subject_id"] is not None:
                    raise ValueError(
                        "Use an existing subject and an unassigned legacy material"
                    )
                conn.execute(
                    "UPDATE documents SET subject_id=%s,collection=%s,section_id=NULL,status='queued',error=NULL WHERE id=%s",
                    (args.subject_id, subject["collection"], args.material_id),
                )
            elif args.command == "regenerate":
                material = conn.execute(
                    "SELECT * FROM documents WHERE id=%s", (args.material_id,)
                ).fetchone()
                if (
                    not material
                    or material["kind"] != "file"
                    or material["status"] == "processing"
                ):
                    raise ValueError("Choose an existing file which is not processing")
                render(
                    settings.storage_dir / str(args.material_id),
                    material["filename"],
                    settings.derived_dir / str(args.material_id),
                    settings,
                )
            else:
                known = {
                    str(row["id"])
                    for row in conn.execute("SELECT id FROM documents").fetchall()
                }
                queued = conn.execute("SELECT material_id FROM file_cleanup").fetchall()
                for row in queued:
                    remove_material_files(settings, row["material_id"])
                    conn.execute(
                        "DELETE FROM file_cleanup WHERE material_id=%s",
                        (row["material_id"],),
                    )
                for base in (settings.storage_dir, settings.derived_dir):
                    if not base.exists():
                        continue
                    for entry in base.iterdir():
                        if (
                            entry.name not in known
                            and time.time() - entry.stat().st_mtime > 3600
                        ):
                            try:
                                material_id = UUID(entry.name)
                            except ValueError:
                                continue
                            remove_material_files(settings, material_id)
    finally:
        database.pool.close()


if __name__ == "__main__":
    main()
