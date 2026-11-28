import asyncio
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from cli.connection import RemoteClient
from cli.device_login import DeviceLogin
from cli.state import LocalState


@pytest.mark.anyio
async def test_browser_approval_is_saved_and_reused_without_password(tmp_path):
    state = LocalState(tmp_path / 'config')
    requests = []

    def respond(request):
        requests.append(request.url.path)
        if request.url.path.endswith('/start'):
            return httpx.Response(200, json={
                'device_code': 'secret-poll-code', 'user_code': 'ABCD1234',
                'verification_uri': 'http://localhost:5173/#/connect?code=ABCD1234',
                'expires_in': 600, 'interval': 0,
            })
        if request.url.path.endswith('/poll'):
            return httpx.Response(200, json={'status': 'approved', 'token': 'saved-token', 'user_id': 'alice', 'device_id': 'device1', 'expires_at': 'later'})
        if request.url.path.endswith('/me'):
            assert request.headers['authorization'] == 'Bearer saved-token'
            return httpx.Response(200, json={'user': {'id': 'alice'}})
        return httpx.Response(204)

    original_client = httpx.AsyncClient
    with patch('cli.device_login.httpx.AsyncClient', side_effect=lambda **kwargs: original_client(**kwargs, transport=httpx.MockTransport(respond))):
        with patch('cli.device_login.webbrowser.open', return_value=True) as browser:
            login = DeviceLogin('http://backend.test', state)
            assert (await login.authenticate())['token'] == 'saved-token'
            assert (await login.authenticate())['token'] == 'saved-token'
            browser.assert_called_once()
            assert requests.count('/api/remote-connect/device/start') == 1
            await login.logout()
    assert state.credentials('http://backend.test') is None


@pytest.mark.anyio
async def test_reconnection_reuses_project_identity():
    project = {'id': 'stable-id', 'name': 'Demo', 'directory': '/tmp'}
    client = RemoteClient('http://backend.test', 'token', project, 'http://website.test')
    with patch('cli.connection.run', new=AsyncMock(side_effect=[OSError('temporary outage'), asyncio.CancelledError])) as run:
        with patch('cli.connection.asyncio.sleep', new=AsyncMock()) as sleep:
            with pytest.raises(asyncio.CancelledError):
                await client.connect()
    assert run.await_count == 2
    assert all(call.args[3] == 'stable-id' for call in run.call_args_list)
    sleep.assert_awaited_once_with(1)
