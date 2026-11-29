from uuid import uuid4

from tests.helpers import login_as


def setup_subject(client):
    login_as(client, "topic-owner@example.edu", "teacher")
    subject = client.post("/api/subjects", json={"name": "Devices"}).json()
    return f"/api/subjects/{subject['id']}", subject


def topic(client, base, name, parent_id=None):
    response = client.post(
        f"{base}/topics", json={"name": name, "parent_id": parent_id}
    )
    assert response.status_code == 201, response.text
    return response.json()


def upload(client, base, content=b"Cats are mammals.", topic_id=None):
    response = client.post(
        f"{base}/materials",
        files={"files": ("notes.txt", content, "text/plain")},
        data={"topic_id": topic_id} if topic_id else {},
    )
    assert response.status_code == 202, response.text
    return response.json()["results"][0]


def test_hierarchy_assign_move_unassign_and_filter(client):
    base, subject = setup_subject(client)
    root = topic(client, base, " Hardware ")
    assert root["name"] == "Hardware"
    child = topic(client, base, "Sensors", root["id"])
    grandchild = topic(client, base, "Temperature", child["id"])
    first = upload(client, base, topic_id=child["id"])["document"]
    second = upload(client, base, b"Rockets fly in space.")["document"]
    assert first["topic_id"] == child["id"]
    assert second["topic_id"] is None
    assert [
        row["id"]
        for row in client.get(
            f"{base}/materials", params={"topic_id": child["id"]}
        ).json()["items"]
    ] == [first["id"]]
    assert [
        row["id"]
        for row in client.get(f"{base}/materials?unassigned_only=true").json()["items"]
    ] == [second["id"]]
    assert (
        client.get(
            f"{base}/materials",
            params={"topic_id": root["id"], "unassigned_only": True},
        ).status_code
        == 422
    )

    move = client.patch(
        f"{base}/materials/topic",
        json={
            "document_ids": [first["id"], second["id"]],
            "topic_id": grandchild["id"],
        },
    )
    assert move.status_code == 200, move.text
    assert all(
        row["topic_id"] == grandchild["id"] and row["status"] == "queued"
        for row in move.json()
    )
    topics = {row["id"]: row for row in client.get(f"{base}/topics").json()}
    assert topics[grandchild["id"]]["source_count"] == 2
    assert topics[child["id"]]["source_count"] == 0
    unassign = client.patch(
        f"{base}/materials/topic",
        json={"document_ids": [first["id"]], "topic_id": None},
    )
    assert unassign.status_code == 200
    assert unassign.json()[0]["topic_id"] is None

    renamed = client.patch(
        f"{base}/topics/{child['id']}", json={"name": "Input devices"}
    )
    assert renamed.status_code == 200
    assert renamed.json()["name"] == "Input devices"
    assert renamed.json()["parent_id"] == root["id"]
    moved = client.patch(f"{base}/topics/{child['id']}", json={"parent_id": None})
    assert moved.status_code == 200
    assert moved.json()["parent_id"] is None
    assert (
        client.patch(
            f"{base}/topics/{child['id']}", json={"parent_id": grandchild["id"]}
        ).status_code
        == 409
    )
    assert (
        client.patch(
            f"{base}/topics/{root['id']}", json={"parent_id": root["id"]}
        ).status_code
        == 409
    )


def test_topic_deletion_preserves_sources_and_source_deletion_removes_files_and_chunks(
    client,
):
    from backend.workers.indexer import IndexWorker

    base, _ = setup_subject(client)
    root = topic(client, base, "Hardware")
    child = topic(client, base, "Sensors", root["id"])
    document = upload(client, base, topic_id=child["id"])["document"]
    knowledge = client.app.state.knowledge
    worker = IndexWorker(knowledge.database, knowledge.embeddings, knowledge.settings)
    worker.process(worker.claim())
    original = knowledge.settings.storage_dir / document["id"]
    assert original.exists()
    assert client.delete(f"{base}/topics/{root['id']}").status_code == 204
    assert client.get(f"{base}/topics").json() == []
    retained = client.get(f"{base}/materials").json()["items"][0]
    assert retained["topic_id"] is None
    assert retained["status"] == "ready"
    assert retained["chunk_count"] > 0
    assert original.exists()
    assert client.delete(f"{base}/materials/{document['id']}").status_code == 204
    assert not original.exists()
    assert client.get(f"{base}/materials").json()["items"] == []
    with knowledge.database.connection() as conn:
        assert (
            conn.execute(
                "SELECT count(*) AS n FROM chunks WHERE document_id=%s",
                (document["id"],),
            ).fetchone()["n"]
            == 0
        )
    assert client.delete(f"{base}/materials/{document['id']}").status_code == 404


def test_cross_subject_references_and_bulk_moves_are_atomic(client):
    base, subject = setup_subject(client)
    other = client.post("/api/subjects", json={"name": "Other"}).json()
    other_base = f"/api/subjects/{other['id']}"
    root = topic(client, base, "Hardware")
    foreign = topic(client, other_base, "Other topic")
    first = upload(client, base)["document"]
    foreign_doc = upload(client, other_base)["document"]
    assert (
        client.post(
            f"{base}/topics", json={"name": "Bad parent", "parent_id": foreign["id"]}
        ).status_code
        == 404
    )
    assert (
        client.patch(
            f"{base}/topics/{root['id']}", json={"parent_id": foreign["id"]}
        ).status_code
        == 404
    )
    assert client.delete(f"{base}/topics/{foreign['id']}").status_code == 404
    assert (
        client.get(f"{base}/materials", params={"topic_id": foreign["id"]}).status_code
        == 404
    )
    assert (
        client.post(
            f"{base}/materials",
            files={"files": ("x.txt", b"new file")},
            data={"topic_id": foreign["id"]},
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"{base}/links",
            json={
                "links": [{"url": "https://example.com", "title": "Example"}],
                "topic_id": foreign["id"],
            },
        ).status_code
        == 404
    )
    for ids, target in [
        ([first["id"], foreign_doc["id"]], root["id"]),
        ([first["id"], str(uuid4())], root["id"]),
        ([first["id"]], foreign["id"]),
    ]:
        assert (
            client.patch(
                f"{base}/materials/topic",
                json={"document_ids": ids, "topic_id": target},
            ).status_code
            == 404
        )
    assert client.get(f"{base}/materials").json()["items"][0]["topic_id"] is None
    assert client.delete(f"{base}/materials/{foreign_doc['id']}").status_code == 404
    assert len(client.get(f"{other_base}/materials").json()["items"]) == 1


def test_topic_access_and_csrf(client):
    base, subject = setup_subject(client)
    root = topic(client, base, "Hardware")
    document = upload(client, base)["document"]
    actions = [
        ("post", f"{base}/topics", {"name": "New"}),
        ("patch", f"{base}/topics/{root['id']}", {"name": "Rename"}),
        ("delete", f"{base}/topics/{root['id']}", None),
        (
            "patch",
            f"{base}/materials/topic",
            {"document_ids": [document["id"]], "topic_id": root["id"]},
        ),
        ("delete", f"{base}/materials/{document['id']}", None),
    ]
    login_as(client, "other-teacher@example.edu", "teacher")
    assert client.get(f"{base}/topics").status_code == 404
    for method, url, body in actions:
        assert client.request(method, url, json=body).status_code == 404
    login_as(client)
    assert client.get(f"{base}/topics").status_code == 404
    assert (
        client.post(
            "/api/subjects/join", json={"code": subject["join_code"]}
        ).status_code
        == 201
    )
    assert client.get(f"{base}/topics").status_code == 200
    for method, url, body in actions:
        assert client.request(method, url, json=body).status_code == 403
    login_as(client, "topic-owner@example.edu", "teacher")
    client.headers.pop("X-CSRF-Token")
    for method, url, body in actions:
        assert client.request(method, url, json=body).status_code == 403
    client.cookies.clear()
    assert client.get(f"{base}/topics").status_code == 401


def test_duplicates_keep_assignment_and_links_support_topics(client):
    base, _ = setup_subject(client)
    root = topic(client, base, "Hardware")
    child = topic(client, base, "Sensors", root["id"])
    first = upload(client, base, topic_id=root["id"])["document"]
    duplicate = upload(client, base, topic_id=child["id"])
    assert duplicate["duplicate"] is True
    assert duplicate["document"]["id"] == first["id"]
    assert duplicate["document"]["topic_id"] == root["id"]
    response = client.post(
        f"{base}/links",
        json={
            "links": [{"url": "https://example.com", "title": "Example"}],
            "topic_id": child["id"],
        },
    )
    assert response.status_code == 202, response.text
    link = response.json()[0]["document"]
    assert link["topic_id"] == child["id"]
    moved = client.patch(
        f"{base}/materials/topic",
        json={"document_ids": [link["id"], link["id"]], "topic_id": root["id"]},
    )
    assert moved.status_code == 200
    assert len(moved.json()) == 1
    assert moved.json()[0]["topic_id"] == root["id"]


def test_validation_and_schema_upgrade_preserve_existing_sources(client):
    base, _ = setup_subject(client)
    for name in ["", "   ", "x" * 201, "bad\x00name"]:
        assert client.post(f"{base}/topics", json={"name": name}).status_code == 422
    root = topic(client, base, "Hardware")
    for patch in [{}, {"name": None}, {"name": " "}, {"unexpected": True}]:
        assert (
            client.patch(f"{base}/topics/{root['id']}", json=patch).status_code == 422
        )
    assert (
        client.patch(
            f"{base}/materials/topic", json={"document_ids": [], "topic_id": None}
        ).status_code
        == 422
    )
    assert (
        client.patch(
            f"{base}/materials/topic", json={"document_ids": [str(uuid4())]}
        ).status_code
        == 422
    )
    document = upload(client, base)["document"]
    db = client.app.state.knowledge.database
    # Simulate the pre-feature schema with a previously uploaded source.
    with db.connection() as conn:
        conn.execute("ALTER TABLE documents DROP COLUMN topic_id")
        conn.execute("DROP TABLE material_topics")
    db.initialize()
    db.initialize()
    retained = client.get(f"{base}/materials").json()["items"][0]
    assert retained["id"] == document["id"]
    assert retained["topic_id"] is None
    assert topic(client, base, "Restored")["name"] == "Restored"


def test_moving_processing_source_preserves_job_and_prevents_premature_deletion(client):
    from backend.workers.indexer import IndexWorker

    base, _ = setup_subject(client)
    target = topic(client, base, "Sensors")
    document = upload(client, base)["document"]
    knowledge = client.app.state.knowledge
    worker = IndexWorker(knowledge.database, knowledge.embeddings, knowledge.settings)
    claimed = worker.claim()
    moved = client.patch(
        f"{base}/materials/topic",
        json={"document_ids": [document["id"]], "topic_id": target["id"]},
    )
    assert moved.status_code == 200
    assert moved.json()[0]["status"] == "processing"
    with knowledge.database.connection() as conn:
        current = conn.execute(
            "SELECT job_token,updated_at FROM documents WHERE id=%s", (document["id"],)
        ).fetchone()
    assert current["job_token"] == claimed["job_token"]
    assert current["updated_at"] == claimed["updated_at"]
    assert client.delete(f"{base}/materials/{document['id']}").status_code == 409
    worker.process(claimed)
    ready = client.get(f"{base}/materials").json()["items"][0]
    assert ready["status"] == "ready" and ready["topic_id"] == target["id"]
    moved_again = client.patch(
        f"{base}/materials/topic",
        json={"document_ids": [document["id"]], "topic_id": None},
    )
    assert moved_again.status_code == 200
    assert moved_again.json()[0]["chunk_count"] == ready["chunk_count"]
    assert moved_again.json()[0]["status"] == "ready"
    assert moved_again.json()[0]["updated_at"] == ready["updated_at"]
