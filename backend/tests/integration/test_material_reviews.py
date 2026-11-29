from unittest.mock import Mock

from backend.schemas.material_review import MaterialReviewReply, MaterialIssue
from backend.workers.material_review import MaterialReviewWorker
from tests.helpers import login_as
from tests.material_helpers import index_all


def setup_material(client):
    login_as(client, "review-owner@example.edu", "teacher")
    subject = client.post("/api/subjects", json={"name": "Science"}).json()
    result = client.post(
        f"/api/subjects/{subject['id']}/materials",
        files={
            "files": ("notes.txt", b"The Earth is flat.", "text/plain"),
        },
    ).json()
    index_all(client)
    return subject, result["results"][0]["document"]["id"]


def test_review_saved_once_with_evidence_and_teacher_only_access(client):
    subject, document_id = setup_material(client)
    llm = Mock()
    llm.complete.return_value = MaterialReviewReply(
        analysis="Incorrect shape of the Earth.",
        issues=[
            MaterialIssue(
                severity="serious",
                quote="The Earth is flat.",
                explanation="This teaches an incorrect planetary shape.",
                replacement="Earth is approximately an oblate spheroid.",
                correction="Earth is approximately an oblate spheroid.",
                certainty="likely_error",
            ),
        ],
    )
    worker = MaterialReviewWorker(client.app.state.knowledge.database, llm)
    job = worker.claim()
    assert job
    assert worker.claim() is None  # An active lease prevents duplicate paid requests.
    worker.process(job)
    assert worker.claim() is None
    llm.complete.assert_called_once()
    url = f"/api/subjects/{subject['id']}/material-reviews"
    review = client.get(url).json()[0]
    assert review["document_id"] == document_id
    assert review["status"] == "completed"
    assert review["sections"][0]["issues"][0]["severity"] == "serious"
    login_as(client, "other-reviewer@example.edu", "teacher")
    assert client.get(url).status_code == 404
    login_as(client)
    client.post("/api/subjects/join", json={"code": subject["join_code"]})
    assert client.get(url).status_code == 403
    assert (
        client.post(
            f"/api/subjects/{subject['id']}/materials/{document_id}/review/retry"
        ).status_code
        == 403
    )


def test_review_excludes_invented_evidence_and_continues(client):
    subject, document_id = setup_material(client)
    llm = Mock()
    llm.complete.return_value = MaterialReviewReply(
        analysis="Unverified claim.",
        issues=[
            MaterialIssue(
                severity="minor",
                quote="invented quote",
                explanation="An error.",
                replacement="Corrected text",
                correction="A fix.",
                certainty="needs_verification",
            )
        ],
    )
    worker = MaterialReviewWorker(client.app.state.knowledge.database, llm)
    worker.process(worker.claim())
    review = client.get(f"/api/subjects/{subject['id']}/material-reviews").json()[0]
    assert review["status"] == "completed"
    assert review["sections"][0]["issues"] == []
    assert "excluded" in review["sections"][0]["verification_warning"]
    assert review["sections"][0]["analysis"] != "Unverified claim."
    with worker.database.connection() as conn:
        conn.execute("DELETE FROM documents WHERE id=%s", (document_id,))
        assert (
            conn.execute(
                "SELECT * FROM material_reviews WHERE document_id=%s", (document_id,)
            ).fetchone()
            is None
        )


def test_one_click_correction_updates_study_text_and_rejects_stale_click(
    client, settings
):
    subject, document_id = setup_material(client)
    llm = Mock()
    llm.complete.return_value = MaterialReviewReply(
        analysis="Incorrect planetary shape.",
        issues=[
            MaterialIssue(
                severity="serious",
                quote="The Earth is flat.",
                replacement="Earth is approximately an oblate spheroid.",
                explanation="Incorrect shape.",
                correction="Use the accepted shape.",
                certainty="likely_error",
            )
        ],
    )
    worker = MaterialReviewWorker(client.app.state.knowledge.database, llm)
    worker.process(worker.claim())
    url = f"/api/subjects/{subject['id']}/material-reviews"
    review = client.get(url).json()[0]
    apply_url = f"/api/subjects/{subject['id']}/materials/{document_id}/review/apply"
    body = {"review_updated_at": review["updated_at"], "ordinal": 0, "issue_index": 0}
    assert client.post(apply_url, json=body).status_code == 202
    assert client.post(apply_url, json=body).status_code == 409
    assert client.get(url).json()[0]["status"] == "waiting"
    index_all(client)
    with worker.database.connection() as conn:
        chunks = conn.execute(
            "SELECT text FROM chunks WHERE document_id=%s", (document_id,)
        ).fetchall()
    assert [chunk["text"] for chunk in chunks] == [
        "Earth is approximately an oblate spheroid."
    ]
    assert (settings.storage_dir / document_id).read_text() == "The Earth is flat."
    assert client.get(url).json()[0]["applied_corrections"] == 1
    assert (
        client.get(url).json()[0]["applied_changes"][0]["quote"] == "The Earth is flat."
    )
    llm.complete.return_value = MaterialReviewReply(
        analysis="No specific issues identified.", issues=[]
    )
    worker.process(worker.claim())
    assert client.get(url).json()[0]["status"] == "completed"
    login_as(client, "other-correction@example.edu", "teacher")
    assert client.post(apply_url, json=body).status_code == 404


def test_review_resumes_passages_after_restart_and_fences_old_jobs(client):
    subject, document_id = setup_material(client)
    with client.app.state.knowledge.database.connection() as conn:
        conn.execute(
            """INSERT INTO chunks (document_id, ordinal, text, embedding)
            VALUES (%s, 1, 'Second passage.', '[0,0,1]'::vector)""",
            (document_id,),
        )
    llm = Mock()
    llm.complete.return_value = MaterialReviewReply(
        analysis="Passage checked.", issues=[]
    )
    worker = MaterialReviewWorker(client.app.state.knowledge.database, llm)
    first = worker.claim()
    worker.process(first)
    restarted = MaterialReviewWorker(worker.database, llm)
    second = restarted.claim()
    assert second["next_ordinal"] == 1
    with worker.database.connection() as conn:
        conn.execute(
            "UPDATE material_reviews SET updated_at=now()-interval '6 minutes' WHERE document_id=%s",
            (document_id,),
        )
    reclaimed = restarted.claim()
    worker.process(second)  # Expired lease cannot publish its response.
    restarted.process(reclaimed)
    review = client.get(f"/api/subjects/{subject['id']}/material-reviews").json()[0]
    assert review["status"] == "completed"
    assert [section["ordinal"] for section in review["sections"]] == [0, 1]


def test_provider_timeout_preserves_progress_and_explains_failure(client):
    from backend.core.helpers import ApiError

    subject, document_id = setup_material(client)
    llm = Mock()
    llm.settings.material_review_timeout_seconds = 30
    llm.complete.side_effect = ApiError(504, "llm_timeout", "The tutor timed out.")
    worker = MaterialReviewWorker(client.app.state.knowledge.database, llm)
    worker.process(worker.claim())
    review = client.get(f"/api/subjects/{subject['id']}/material-reviews").json()[0]
    assert review["status"] == "failed"
    assert "timed out" in review["error"]
    assert "30s" in review["error"]
    assert "Completed passages are saved" in review["error"]
    assert worker.claim() is None  # No unbounded automatic paid retries.
    retry = f"/api/subjects/{subject['id']}/materials/{document_id}/review/retry"
    assert client.post(retry).status_code == 202
    assert client.post(retry).status_code == 409
    llm.complete.side_effect = None
    llm.complete.return_value = MaterialReviewReply(analysis="Checked.", issues=[])
    worker.process(worker.claim())
    assert (
        client.get(f"/api/subjects/{subject['id']}/material-reviews").json()[0][
            "status"
        ]
        == "completed"
    )
