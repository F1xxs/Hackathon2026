from datetime import timedelta

import pytest

from backend.api.conversations import context
from backend.db.database import Database
from backend.workers.indexer import IndexWorker
from tests.helpers import ADMIN, AGENT, chat, enroll, login_as
from tests.visual_helpers import image_bytes, mixed_pdf, pptx_bytes

BASE = "/api/subjects/sub_math"


def teacher(client):
    student = login_as(client)
    enroll(client, student)
    login_as(client, "teacher@example.edu", "teacher")
    return student


def section(client, title="First lecture", **overrides):
    response = client.post(
        BASE + "/sections",
        json={"type": "lecture", "number": 1, "title": title, **overrides},
    )
    assert response.status_code == 201, response.text
    return response.json()


def upload(client, filename, content, section_id=None):
    response = client.post(
        BASE + "/materials",
        data={"section_id": section_id} if section_id else {},
        files={"files": (filename, content)},
    )
    assert response.status_code == 202, response.text
    result = response.json()["results"][0]
    assert result["document"], result
    return result


def drain(client):
    service = client.app.state.knowledge
    worker = IndexWorker(service.database, service.embeddings, service.settings)
    while job := worker.claim():
        worker.process(job)
    worker.close()


@pytest.mark.parametrize(
    ("filename", "content"),
    [
        ("image.png", image_bytes()),
        ("image.jpg", image_bytes("JPEG")),
        ("image.webp", image_bytes("WEBP")),
    ],
)
def test_images_analysis_and_usage(client, visual_runtime, filename, content):
    teacher(client)
    material = upload(client, filename, content)["document"]
    drain(client)
    analyses = client.get(f"{BASE}/materials/{material['id']}/analysis").json()
    assert len(analyses) == 1 and analyses[0]["status"] == "ready"
    assert analyses[0]["extracted_text"] != analyses[0]["visual_description"]
    assert (
        analyses[0]["model"] == "mock-vision" and analyses[0]["analysis_version"] == 1
    )
    assert client.get(analyses[0]["image_url"]).status_code == 200
    with client.app.state.knowledge.database.connection() as conn:
        assert (
            conn.execute("SELECT sum(input_tokens) AS n FROM ai_usage").fetchone()["n"]
            > 0
        )
    assert visual_runtime["calls"] == 1


def test_mixed_pdf_and_presentation_notes_privacy(client, visual_runtime):
    teacher(client)
    pdf = upload(client, "mixed.pdf", mixed_pdf())["document"]
    slides = upload(client, "slides.pptx", pptx_bytes())["document"]
    drain(client)
    pdf_units = client.get(f"{BASE}/materials/{pdf['id']}/analysis").json()
    assert [item["position"] for item in pdf_units] == [1, 2, 3]
    assert (
        "Native text" in pdf_units[0]["source_text"]
        and pdf_units[0]["extracted_text"] == ""
    )
    assert pdf_units[1]["extracted_text"] and pdf_units[2]["visual_description"]
    slide_units = client.get(f"{BASE}/materials/{slides['id']}/analysis").json()
    assert "Visible slide text" in slide_units[0]["source_text"]
    assert "PRIVATE_SPEAKER_NOTES" in slide_units[0]["teacher_notes"]
    assert client.get(f"{BASE}/materials/{slides['id']}/download").status_code == 200
    assert (
        client.get(
            f"/api/knowledge/documents/{slides['id']}/download", headers=AGENT
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/knowledge/downloads",
            headers=AGENT,
            json={"document_ids": [slides["id"]]},
        ).status_code
        == 403
    )
    login_as(client)
    student_view = client.get(f"{BASE}/materials/{slides['id']}/analysis")
    assert (
        student_view.status_code == 200
        and "teacher_notes" not in student_view.text
        and "PRIVATE_SPEAKER_NOTES" not in student_view.text
    )
    assert client.get(f"{BASE}/materials/{slides['id']}/download").status_code == 403
    assert client.get(slide_units[0]["image_url"]).status_code == 200
    result = client.post(BASE + "/materials/search", json={"query": "diagram"}).json()
    assert result["hits"] and "PRIVATE_SPEAKER_NOTES" not in str(result)
    cid = chat(client)
    with client.app.state.knowledge.database.connection() as conn:
        record = conn.execute("SELECT * FROM chats WHERE id=%s", (cid,)).fetchone()
        bundle = context(conn, record, client.app.state.knowledge)
    assert 0 < len(bundle["images"]) <= client.app.state.settings.tutor_max_images
    assert all(
        image.startswith("data:image/jpeg;base64,") for image in bundle["images"]
    )
    assert "PRIVATE_SPEAKER_NOTES" not in str(bundle)
    login_as(client, "outsider@example.edu")
    assert client.get(slide_units[0]["image_url"]).status_code == 404


def test_sections_moves_duplicates_and_links_do_not_reanalyze(client, visual_runtime):
    teacher(client)
    first, second = (
        section(client),
        section(client, "Second", type="week", number=2, sort_order=5),
    )
    material = upload(client, "diagram.png", image_bytes(), first["id"])["document"]
    drain(client)
    calls = visual_runtime["calls"]
    duplicate = upload(client, "same.png", image_bytes(), second["id"])
    assert duplicate["duplicate"] and duplicate["section_conflict"]
    assert duplicate["document"]["section_id"] == first["id"]
    assert (
        client.patch(
            f"{BASE}/materials/{material['id']}", json={"section_id": second["id"]}
        ).status_code
        == 200
    )
    hit = client.post(
        BASE + "/materials/search",
        json={"query": "diagram", "section_id": second["id"]},
    ).json()["hits"][0]
    assert hit["section"]["id"] == second["id"] and hit["filename"] == "diagram.png"
    assert (
        client.post(
            BASE + "/materials/search",
            json={"query": "diagram", "section_id": first["id"]},
        ).json()["hits"]
        == []
    )
    assert visual_runtime["calls"] == calls
    links = {
        "section_id": first["id"],
        "links": [
            {
                "url": "https://example.org/source",
                "title": "Course link",
                "description": "Topic notes",
            }
        ],
    }
    linked = client.post(BASE + "/materials/links", json=links).json()[0]
    assert linked["document"]["subject_id"] == "sub_math"
    links["section_id"] = second["id"]
    assert client.post(BASE + "/materials/links", json=links).json()[0][
        "section_conflict"
    ]
    assert client.delete(BASE + "/sections/" + second["id"]).status_code == 204
    assert client.get(f"{BASE}/materials/{material['id']}").json()["section_id"] is None
    assert client.get(f"{BASE}/materials/{material['id']}").json()["status"] == "ready"
    assert (
        client.patch(
            BASE + "/sections/" + first["id"],
            json={"type": "part", "number": None, "title": "Renamed", "sort_order": 3},
        ).status_code
        == 200
    )


def test_retry_reuses_successful_units_and_restart_fencing(client, visual_runtime):
    teacher(client)
    visual_runtime["fail_at"] = 2
    material = upload(client, "mixed.pdf", mixed_pdf())["document"]
    drain(client)
    assert client.get(f"{BASE}/materials/{material['id']}").json()["status"] == "failed"
    assert (
        client.post(BASE + "/materials/search", json={"query": "diagram"}).json()[
            "hits"
        ]
        == []
    )
    visual_runtime["fail_at"] = None
    before = visual_runtime["calls"]
    assert client.post(f"{BASE}/materials/{material['id']}/retry").status_code == 202
    service = client.app.state.knowledge
    old = IndexWorker(service.database, service.embeddings, service.settings)
    job = old.claim()
    with service.database.connection() as conn:
        conn.execute(
            "UPDATE documents SET updated_at=updated_at-%s WHERE id=%s",
            (timedelta(minutes=6), material["id"]),
        )
    restarted = IndexWorker(service.database, service.embeddings, service.settings)
    new_job = restarted.claim()
    restarted.process(new_job)
    old.process(job)
    assert client.get(f"{BASE}/materials/{material['id']}").json()["status"] == "ready"
    assert visual_runtime["calls"] == before + 1
    with service.database.connection() as conn:
        assert (
            conn.execute(
                "SELECT count(*) AS n FROM material_analyses WHERE material_id=%s",
                (material["id"],),
            ).fetchone()["n"]
            == 3
        )
        rows = conn.execute(
            "SELECT ordinal FROM chunks WHERE document_id=%s", (material["id"],)
        ).fetchall()
        assert len(rows) == len({r["ordinal"] for r in rows})
    derived = service.settings.derived_dir / material["id"]
    assert derived.exists()
    assert client.delete(f"{BASE}/materials/{material['id']}").status_code == 204
    assert (
        not derived.exists()
        and not (service.settings.storage_dir / material["id"]).exists()
    )
    old.close()
    restarted.close()


def test_rejected_content_is_isolated_and_subject_is_explicit(client, visual_runtime):
    teacher(client)
    response = client.post(
        BASE + "/materials",
        files=[
            ("files", ("fake.png", b"not an image")),
            ("files", ("good.png", image_bytes())),
        ],
    )
    assert response.status_code == 202
    assert (
        response.json()["results"][0]["error"]
        and response.json()["results"][1]["document"]
    )
    assert (
        client.post(
            "/api/knowledge/files",
            headers=ADMIN,
            files={"files": ("notes.txt", b"notes")},
        ).status_code
        == 422
    )
    client.app.state.settings.max_image_pixels = 100
    result = client.post(
        BASE + "/materials", files={"files": ("too-large.png", image_bytes())}
    ).json()["results"][0]
    assert result["error"] and result["document"] is None


def test_migration_preserves_legacy_and_quarantines_unmapped(settings, monkeypatch):
    original_glob = __import__("pathlib").Path.glob

    def no_migrations(path, pattern):
        return iter(()) if path.name == "migrations" else original_glob(path, pattern)

    db = Database(settings)
    with monkeypatch.context() as patch:
        patch.setattr("pathlib.Path.glob", no_migrations)
        db.open()
    with db.connection() as conn:
        conn.execute(
            "INSERT INTO app_users VALUES ('teacher','teacher@legacy.test','hash','Teacher','teacher')"
        )
        conn.execute(
            "INSERT INTO subjects VALUES ('legacy','Legacy','teacher','legacy-files')"
        )
        conn.execute(
            "INSERT INTO documents(id,kind,title,collection,status) VALUES ('00000000-0000-0000-0000-000000000001','file','Old','legacy-files','ready'),('00000000-0000-0000-0000-000000000002','file','Unknown','unmapped','ready')"
        )
    db.initialize()
    db.initialize()
    with db.connection() as conn:
        rows = conn.execute(
            "SELECT subject_id,section_id,status FROM documents ORDER BY id"
        ).fetchall()
        assert rows[0] == {
            "subject_id": "legacy",
            "section_id": None,
            "status": "ready",
        }
        assert rows[1]["subject_id"] is None and rows[1]["status"] == "failed"
        assert (
            conn.execute("SELECT count(*) AS n FROM schema_migrations").fetchone()["n"]
            == 1
        )
    db.pool.close()


def test_section_reorder_foreign_sections_and_student_mutations(client, visual_runtime):
    teacher(client)
    first, second = section(client), section(client, "Second", type="part")
    reordered = client.put(
        BASE + "/sections/order", json={"section_ids": [second["id"], first["id"]]}
    )
    assert reordered.status_code == 200
    assert [item["id"] for item in reordered.json()] == [second["id"], first["id"]]
    assert (
        client.put(
            BASE + "/sections/order", json={"section_ids": [first["id"], first["id"]]}
        ).status_code
        == 422
    )
    assert [item["id"] for item in client.get(BASE + "/sections").json()] == [
        second["id"],
        first["id"],
    ]
    from uuid import uuid4

    unknown = str(uuid4())
    assert (
        client.post(
            BASE + "/materials",
            data={"section_id": unknown},
            files={"files": ("x.txt", b"text")},
        ).status_code
        == 404
    )
    material = upload(client, "notes.txt", b"Course notes", first["id"])["document"]
    login_as(client)
    assert (
        client.post(
            BASE + "/sections", json={"type": "week", "title": "Forbidden"}
        ).status_code
        == 403
    )
    assert (
        client.patch(
            f"{BASE}/materials/{material['id']}", json={"section_id": None}
        ).status_code
        == 403
    )
    assert (
        client.post(
            BASE + "/materials/links",
            json={"links": [{"url": "https://example.org", "title": "Denied"}]},
        ).status_code
        == 403
    )


def test_failed_save_cleanup_is_durable_and_does_not_abort_batch(
    client, visual_runtime, monkeypatch
):
    teacher(client)
    from backend.services import knowledge

    def interrupted_cleanup(*args):
        raise OSError("Simulated transient disk error")

    with monkeypatch.context() as patch:
        patch.setattr(knowledge, "remove_material_files", interrupted_cleanup)
        response = client.post(
            BASE + "/materials",
            files=[
                ("files", ("bad.png", b"invalid")),
                ("files", ("ok.txt", b"Valid course notes")),
            ],
        )
    assert response.status_code == 202
    assert (
        response.json()["results"][0]["error"]
        and response.json()["results"][1]["document"]
    )
    service = client.app.state.knowledge
    with service.database.connection() as conn:
        queued = conn.execute("SELECT material_id FROM file_cleanup").fetchall()
    assert len(queued) == 1
    worker = IndexWorker(service.database, service.embeddings, service.settings)
    with monkeypatch.context() as patch:
        patch.setattr(
            "backend.workers.indexer.remove_material_files", interrupted_cleanup
        )
        worker.cleanup()  # An undeletable file must not block processing other jobs.
    worker.cleanup()
    worker.close()
    assert not (service.settings.storage_dir / str(queued[0]["material_id"])).exists()
    assert len(list(service.settings.storage_dir.iterdir())) == 1


def test_orphan_sweep_preserves_recent_and_recorded_originals(client, visual_runtime):
    import os
    import time
    from uuid import uuid4

    from backend.services.storage import cleanup_orphans

    teacher(client)
    material = upload(client, "notes.txt", b"Recorded course material")["document"]
    service = client.app.state.knowledge
    original = service.settings.storage_dir / material["id"]
    old = service.settings.storage_dir / str(uuid4())
    recent = service.settings.storage_dir / str(uuid4())
    old.write_bytes(b"Interrupted unrecorded save")
    recent.write_bytes(b"Still saving")
    for path in (original, old):
        os.utime(path, (time.time() - 7200, time.time() - 7200))
    cleanup_orphans(service.database, service.settings)
    assert original.exists() and recent.exists() and not old.exists()
