"""Persistent per-unit analysis cache, independent of original files and sections."""

import hashlib
from collections.abc import Iterator
from pathlib import Path
from uuid import uuid4

from psycopg.types.json import Jsonb

from backend.services.extraction import TextChunk, document_chunks, split_chunks
from backend.services.rendering import render
from backend.services.vision import Vision

VISUAL_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".pdf", ".pptx"}


class MaterialProcessor:
    def __init__(self, database, settings, own_job):
        self.database, self.settings, self.own_job = database, settings, own_job
        self.vision = Vision(settings, database)

    def chunks(self, document: dict) -> Iterator[TextChunk]:
        suffix = Path(document["filename"] or "").suffix.lower()
        if document["kind"] != "file" or suffix not in VISUAL_SUFFIXES:
            yield from document_chunks(document, self.settings)
            return
        destination = self.settings.derived_dir / str(document["id"])
        with self.database.connection() as conn:
            cached = conn.execute(
                "SELECT * FROM material_analyses WHERE material_id=%s AND analysis_version=%s ORDER BY position",
                (document["id"], self.settings.analysis_version),
            ).fetchall()
        # Original fingerprints are stable across metadata moves and derived-image regeneration.
        fingerprint = hashlib.sha256(
            f"{document['sha256']}|{self.settings.analysis_version}|{self.settings.vision_model}".encode()
        ).hexdigest()
        if cached and all(
            row["fingerprint"] == fingerprint
            and (destination / row["image_name"]).is_file()
            for row in cached
        ):
            units = cached
        else:
            self.heartbeat(document)
            rendered = render(
                self.settings.storage_dir / str(document["id"]),
                document["filename"],
                destination,
                self.settings,
            )
            units = []
            with self.database.connection() as conn:
                self.own_job(conn, document)
                for unit in rendered:
                    row = conn.execute(
                        """INSERT INTO material_analyses(id,material_id,kind,position,source_text,teacher_notes,
                        analysis_version,fingerprint,image_name,needs_vision,embedded_images)
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                        ON CONFLICT(material_id,kind,position,analysis_version) DO UPDATE SET
                        source_text=EXCLUDED.source_text,teacher_notes=EXCLUDED.teacher_notes,image_name=EXCLUDED.image_name,
                        embedded_images=EXCLUDED.embedded_images,
                        status=CASE WHEN material_analyses.fingerprint=EXCLUDED.fingerprint THEN material_analyses.status ELSE 'queued' END,
                        fingerprint=EXCLUDED.fingerprint RETURNING *""",
                        (
                            uuid4(),
                            document["id"],
                            unit["kind"],
                            unit["position"],
                            unit["source_text"],
                            unit["teacher_notes"],
                            self.settings.analysis_version,
                            fingerprint,
                            unit["image_name"],
                            unit["needs_vision"],
                            Jsonb(unit["embedded_images"]),
                        ),
                    ).fetchone()
                    units.append(row)
        total_characters = 0
        for row in units:
            self.heartbeat(document)
            if row["status"] != "ready":
                with self.database.connection() as conn:
                    self.own_job(conn, document)
                    conn.execute(
                        "UPDATE material_analyses SET status='processing',error=NULL,model=%s,updated_at=now() WHERE id=%s",
                        (
                            self.settings.vision_model
                            if row["needs_vision"]
                            else "native",
                            row["id"],
                        ),
                    )
                try:
                    if row["needs_vision"]:
                        self.vision.check()
                        self.heartbeat(document)
                    content = (
                        self.vision.analyze(
                            destination / row["image_name"], document["id"], row["id"]
                        ).model_dump()
                        if row["needs_vision"]
                        else {
                            "extracted_text": "",
                            "visual_description": "",
                            "uncertainty": "",
                        }
                    )
                    with self.database.connection() as conn:
                        self.own_job(conn, document)
                        row = conn.execute(
                            """UPDATE material_analyses SET status='ready',error=NULL,extracted_text=%s,
                            visual_description=%s,uncertainty=%s,updated_at=now() WHERE id=%s RETURNING *""",
                            (
                                content["extracted_text"].replace("\x00", ""),
                                content["visual_description"].replace("\x00", ""),
                                content["uncertainty"].replace("\x00", ""),
                                row["id"],
                            ),
                        ).fetchone()
                except Exception as exc:
                    with self.database.connection() as conn:
                        self.own_job(conn, document)
                        conn.execute(
                            "UPDATE material_analyses SET status='failed',error=%s,updated_at=now() WHERE id=%s",
                            (str(exc)[:1000], row["id"]),
                        )
                    raise
            parts = []
            if row["source_text"].strip():
                parts.append("Source text (native extraction):\n" + row["source_text"])
            if row["extracted_text"].strip():
                parts.append(
                    "Source transcription by vision (verify uncertain regions):\n"
                    + row["extracted_text"]
                )
            if row["visual_description"].strip():
                parts.append(
                    "AI visual description / interpretation, not source text:\n"
                    + row["visual_description"]
                )
            if row["uncertainty"].strip():
                parts.append("Uncertain or unreadable content:\n" + row["uncertainty"])
            text = (
                "\n\n".join(parts)
                or "No readable content. This image/page is blank or unreadable."
            )
            total_characters += len(text)
            if total_characters > self.settings.max_text_chars:
                raise ValueError("Visual analysis exceeds the text limit")
            yield from split_chunks(
                iter(
                    [
                        TextChunk(
                            text,
                            row["position"] if row["kind"] == "page" else None,
                            row["id"],
                            row["position"] if row["kind"] == "slide" else None,
                        )
                    ]
                ),
                self.settings.chunk_size,
                self.settings.chunk_overlap,
            )

    def heartbeat(self, document: dict) -> None:
        with self.database.connection() as conn:
            self.own_job(conn, document)
