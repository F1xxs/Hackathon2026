import asyncio
import socket
import time
import webbrowser

import httpx

from cli.state import LocalState


class DeviceLogin:
    def __init__(self, backend: str, state: LocalState) -> None:
        self.backend = backend
        self.state = state

    async def authenticate(self) -> dict:
        async with httpx.AsyncClient(base_url=self.backend, timeout=15, follow_redirects=False) as client:
            credentials = self.state.credentials(self.backend)
            if credentials:
                response = await client.get('/api/remote-connect/device/me', headers={"Authorization": "Bearer " + credentials["token"]})
                if response.status_code == 200:
                    if response.json()["user"]["id"] != credentials["user_id"]:
                        raise ValueError("Saved CLI account does not match the backend. Run remote-connect logout.")
                    return credentials
                if response.status_code != 401:
                    response.raise_for_status()
                self.state.forget_credentials(self.backend)
            response = await client.post('/api/remote-connect/device/start', json={"name": socket.gethostname()[:200] or "Local CLI"})
            response.raise_for_status()
            request = response.json()
            print(f"Approve this CLI in your browser:\n{request['verification_uri']}", flush=True)
            print(f"Check code: {request['user_code']}\nWaiting for approval…", flush=True)
            try:
                await asyncio.to_thread(webbrowser.open, request["verification_uri"], new=2)
            except webbrowser.Error:
                pass
            deadline = time.monotonic() + request["expires_in"]
            while time.monotonic() < deadline:
                await asyncio.sleep(request["interval"])
                response = await client.post('/api/remote-connect/device/poll', json={"device_code": request["device_code"]})
                if response.status_code in {403, 410}:
                    raise ValueError(response.json()["error"]["message"])
                response.raise_for_status()
                result = response.json()
                if result["status"] == "pending":
                    continue
                credentials = {key: result[key] for key in ("token", "user_id", "device_id", "expires_at")}
                self.state.save_credentials(self.backend, credentials)
                print("Signed in. Future runs will reuse this approval.", flush=True)
                return credentials
            raise ValueError("Browser approval timed out. Run remote-connect again.")

    async def logout(self) -> None:
        credentials = self.state.credentials(self.backend)
        if not credentials:
            print("No saved sign-in for this backend.")
            return
        async with httpx.AsyncClient(base_url=self.backend, timeout=15, follow_redirects=False) as client:
            response = await client.post('/api/remote-connect/device/logout', headers={"Authorization": "Bearer " + credentials["token"]})
            if response.status_code not in {204, 401}:
                response.raise_for_status()
        self.state.forget_credentials(self.backend)
        print("Signed out. Saved projects are kept for your next sign-in.")
