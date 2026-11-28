from tests.helpers import login_as


def test_teacher_create_rename_upload_and_material_scope(client):
    teacher_id = login_as(client, "owner@example.edu", "teacher")
    created = client.post("/api/subjects", json={"name": " Biology "})
    assert created.status_code == 201, created.text
    subject = created.json()
    subject_id = subject["id"]
    assert subject["name"] == "Biology"
    assert subject["teacher"]["id"] == teacher_id
    assert client.get("/api/subjects").json()["items"] == [subject]
    assert client.get(f"/api/subjects/{subject_id}/materials").json()["items"] == []

    upload = client.post(
        f"/api/subjects/{subject_id}/materials",
        files=[
            (
                "files",
                ("notes.txt", b"Plants use sunlight to make glucose.", "text/plain"),
            ),
            (
                "files",
                ("unsupported.exe", b"not supported", "application/octet-stream"),
            ),
        ],
    )
    assert upload.status_code == 202, upload.text
    results = upload.json()["results"]
    assert results[0]["document"]["collection"] == subject_id
    assert results[1]["error"]
    material_id = results[0]["document"]["id"]

    renamed = client.patch(
        f"/api/subjects/{subject_id}", json={"name": "Plant biology"}
    )
    assert renamed.status_code == 200
    assert renamed.json()["name"] == "Plant biology"
    listed = client.get(f"/api/subjects/{subject_id}/materials").json()["items"]
    assert [item["id"] for item in listed] == [material_id]

    second = client.post("/api/subjects", json={"name": "History"}).json()["id"]
    assert client.get(f"/api/subjects/{second}/materials").json()["items"] == []
    assert (
        client.patch(f"/api/subjects/{subject_id}", json={"name": " "}).status_code
        == 422
    )


def test_student_and_other_teacher_cannot_manage_subjects(client):
    login_as(client, "owner@example.edu", "teacher")
    subject_id = client.post("/api/subjects", json={"name": "Biology"}).json()["id"]
    login_as(client, "other@example.edu", "teacher")
    assert (
        client.patch(
            f"/api/subjects/{subject_id}", json={"name": "Changed"}
        ).status_code
        == 404
    )
    assert client.get(f"/api/subjects/{subject_id}/materials").status_code == 404
    assert (
        client.post(
            f"/api/subjects/{subject_id}/materials",
            files={"files": ("notes.txt", b"notes", "text/plain")},
        ).status_code
        == 404
    )

    student_id = login_as(client)
    assert client.post("/api/subjects", json={"name": "Not allowed"}).status_code == 403
    assert (
        client.patch(
            f"/api/subjects/{subject_id}", json={"name": "Changed"}
        ).status_code
        == 403
    )
    assert client.get(f"/api/subjects/{subject_id}/materials").status_code == 404
    with client.app.state.knowledge.database.connection() as conn:
        conn.execute(
            "INSERT INTO memberships(subject_id,user_id) VALUES (%s,%s)",
            (subject_id, student_id),
        )
    assert client.get(f"/api/subjects/{subject_id}/materials").status_code == 200
    assert (
        client.post(
            f"/api/subjects/{subject_id}/materials",
            files={"files": ("notes.txt", b"notes", "text/plain")},
        ).status_code
        == 403
    )
    client.headers.pop("X-CSRF-Token")
    assert client.post("/api/subjects", json={"name": "No CSRF"}).status_code == 403
