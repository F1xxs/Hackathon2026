"""Reproducible 300-file load exercise; AI and PowerPoint layout renderer are mocked."""

import json
import time
from pathlib import Path

from backend.workers.indexer import IndexWorker
from tests.helpers import enroll, login_as
from tests.visual_helpers import image_bytes, mixed_pdf, pptx_bytes


def test_three_hundred_mixed_files_across_batches(client, visual_runtime, tmp_path):
    student = login_as(client)
    enroll(client, student)
    login_as(client, "teacher@example.edu", "teacher")
    service = client.app.state.knowledge
    service.settings.max_files_per_request = 5
    cases = []
    for number in range(50):
        color = (number * 4, 50, 100)
        cases.extend(
            [
                (f"{number}.txt", f"Course text {number}".encode()),
                (f"{number}.png", image_bytes("PNG", color)),
                (f"{number}.jpg", image_bytes("JPEG", color)),
                (f"{number}.webp", image_bytes("WEBP", color)),
                (f"{number}.pdf", mixed_pdf()),
                (f"{number}.pptx", pptx_bytes(str(number))),
            ]
        )
    started = time.monotonic()
    accepted = []
    rejected = 0
    duplicates = 0
    for offset in range(0, len(cases), 5):
        response = client.post(
            "/api/subjects/sub_math/materials",
            files=[
                ("files", (name, data)) for name, data in cases[offset : offset + 5]
            ],
        )
        assert response.status_code == 202, response.text
        for result in response.json()["results"]:
            if result["document"]:
                accepted.append(result["document"]["id"])
                duplicates += result["duplicate"]
            else:
                rejected += 1
    assert (
        len(accepted) == 300
        and len(set(accepted)) == 300
        and duplicates == 0
        and rejected == 0
    )
    worker = IndexWorker(service.database, service.embeddings, service.settings)
    processed = 0
    while job := worker.claim():
        worker.process(job)
        processed += 1
        if processed == 100:
            worker.close()
            worker = IndexWorker(service.database, service.embeddings, service.settings)
    worker.close()
    with service.database.connection() as conn:
        statuses = {
            row["status"]: row["n"]
            for row in conn.execute(
                "SELECT status,count(*) AS n FROM documents GROUP BY status"
            ).fetchall()
        }
        totals = conn.execute(
            "SELECT count(*) AS n,count(DISTINCT id) AS unique_n FROM documents"
        ).fetchone()
        repeated = conn.execute(
            "SELECT document_id,ordinal,count(*) FROM chunks GROUP BY document_id,ordinal HAVING count(*)>1"
        ).fetchall()
    assert totals["n"] == totals["unique_n"] == 300
    assert statuses.get("ready", 0) + statuses.get("failed", 0) == 300 and not repeated
    assert statuses.get("ready", 0) == 300, statuses
    report = {
        "files": 300,
        "batches": 60,
        "accepted": len(accepted),
        "rejected": rejected,
        "duplicates": duplicates,
        "terminal_statuses": statuses,
        "lost_records": 0,
        "duplicate_vector_rows": len(repeated),
        "worker_restarted_after": 100,
        "vision_calls": visual_runtime["calls"],
        "elapsed_seconds": round(time.monotonic() - started, 2),
        "mocked": [
            "AI providers",
            "PowerPoint layout renderer; real slide text/image/notes extraction",
        ],
        "real": [
            "HTTP multipart ingestion",
            "PostgreSQL/pgvector",
            "image decoding",
            "PDF rendering",
            "persistent job claims",
        ],
    }
    report_path = Path(__file__).parents[2] / "docs/load-test-result.json"
    report_path.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report))
