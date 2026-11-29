import hashlib

from tests.helpers import login_as


def test_pairing_requires_approval_and_issues_remote_only_revocable_token(client):
    started = client.post('/api/remote-connect/device/start', json={'name': 'Test laptop'}).json()
    assert '#/connect?code=' + started['user_code'] in started['verification_uri']
    body = {'device_code': started['device_code']}
    assert client.post('/api/remote-connect/device/poll', json=body).json() == {'status': 'pending'}
    assert client.get('/api/remote-connect/device/requests/' + started['user_code']).status_code == 401
    user_id = login_as(client)
    assert client.get('/api/remote-connect/device/requests/' + started['user_code']).json()['name'] == 'Test laptop'
    approval = {'user_code': started['user_code']}
    assert client.post('/api/remote-connect/device/approve', json=approval, headers={'X-CSRF-Token': 'wrong'}).status_code == 403
    assert client.post('/api/remote-connect/device/approve', json=approval).status_code == 204
    assert client.post('/api/remote-connect/device/approve', json=approval).status_code == 409
    result = client.post('/api/remote-connect/device/poll', json=body).json()
    assert result['status'] == 'approved'
    assert result['user_id'] == user_id
    assert client.post('/api/remote-connect/device/poll', json=body).status_code == 410
    with client.app.state.knowledge.database.connection() as conn:
        row = conn.execute('SELECT token_hash FROM remote_devices WHERE id=%s', (result['device_id'],)).fetchone()
        assert row['token_hash'] == hashlib.sha256(result['token'].encode()).hexdigest()
    client.cookies.clear()
    headers = {'Authorization': 'Bearer ' + result['token']}
    assert client.get('/api/auth/me', headers=headers).status_code == 401
    assert client.get('/api/remote-connect/device/me', headers=headers).json()['user']['id'] == user_id
    assert client.post('/api/remote-connect/device/logout', headers=headers).status_code == 204
    assert client.get('/api/remote-connect/device/me', headers=headers).status_code == 401


def test_pairing_can_be_denied_and_expired(client):
    login_as(client)
    denied = client.post('/api/remote-connect/device/start', json={'name': 'Denied CLI'}).json()
    assert client.post('/api/remote-connect/device/approve', json={'user_code': denied['user_code'], 'approved': False}).status_code == 204
    assert client.post('/api/remote-connect/device/poll', json={'device_code': denied['device_code']}).status_code == 403
    expired = client.post('/api/remote-connect/device/start', json={'name': 'Expired CLI'}).json()
    with client.app.state.knowledge.database.connection() as conn:
        conn.execute("UPDATE remote_device_requests SET expires_at=now()-interval '1 second' WHERE user_code=%s", (expired['user_code'],))
    assert client.post('/api/remote-connect/device/approve', json={'user_code': expired['user_code']}).status_code == 409
    assert client.post('/api/remote-connect/device/poll', json={'device_code': expired['device_code']}).status_code == 410


def test_expired_device_token_is_rejected(client):
    login_as(client)
    started = client.post('/api/remote-connect/device/start', json={'name': 'Laptop'}).json()
    client.post('/api/remote-connect/device/approve', json={'user_code': started['user_code']})
    result = client.post('/api/remote-connect/device/poll', json={'device_code': started['device_code']}).json()
    with client.app.state.knowledge.database.connection() as conn:
        conn.execute("UPDATE remote_devices SET expires_at=now()-interval '1 second' WHERE id=%s", (result['device_id'],))
    assert client.get('/api/remote-connect/device/me', headers={'Authorization': 'Bearer ' + result['token']}).status_code == 401


def test_chat_project_can_be_attached_reconnected_and_detached_only_to_owned_projects(
    client,
):
    from tests.helpers import chat, enroll

    user_id = login_as(client)
    enroll(client, user_id)
    chat_id = chat(client)
    with client.app.state.knowledge.database.connection() as conn:
        conn.execute(
            "INSERT INTO remote_projects(id,user_id,name) VALUES ('remembered',%s,'Demo')",
            (user_id,),
        )
        conn.execute(
            "INSERT INTO remote_projects(id,user_id,name) VALUES ('foreign','teacher_1','Other project')"
        )
    endpoint = f"/api/chats/{chat_id}/project"
    assert client.patch(endpoint, json={"connection_id": "foreign"}).status_code == 404
    assert client.patch(endpoint, json={"connection_id": "missing"}).status_code == 404
    response = client.patch(endpoint, json={"connection_id": "remembered"})
    assert response.status_code == 200
    assert response.json()["id"] == chat_id
    assert response.json()["connection_id"] == "remembered"
    chats = client.get("/api/subjects/sub_math/chats").json()["items"]
    assert chats[0]["id"] == chat_id
    assert chats[0]["connection_id"] == "remembered"
    project = client.get("/api/remote-connect/projects").json()[0]
    assert project["id"] == "remembered"
    assert not project["connected"]
    detached = client.patch(endpoint, json={"connection_id": None})
    assert detached.status_code == 200
    assert detached.json()["connection_id"] is None
    with client.app.state.knowledge.database.connection() as conn:
        row = conn.execute(
            "SELECT connection_id, project_events FROM chats WHERE id=%s", (chat_id,)
        ).fetchone()
        assert row["connection_id"] is None
        assert row["project_events"] == []
        conn.execute(
            "UPDATE chats SET connection_id='legacy-session' WHERE id=%s", (chat_id,)
        )
    reconnected = client.patch(endpoint, json={"connection_id": "remembered"})
    assert reconnected.status_code == 200
    assert reconnected.json()["connection_id"] == "remembered"
