from urllib.parse import urlsplit

import httpx


async def login(backend: str, email: str, password: str, origin: str | None = None) -> str:
    url = urlsplit(backend)
    async with httpx.AsyncClient(timeout=15, follow_redirects=False) as client:
        response = await client.post(
            backend.rstrip("/") + "/api/auth/login",
            headers={"Origin": origin or f"{url.scheme}://{url.netloc}"},
            json={"email": email, "password": password},
        )
        if response.status_code == 403:
            raise ValueError("Login origin was rejected. Set --origin to the website's allowed origin.")
        if response.status_code != 200:
            raise ValueError("Login failed. Check your credentials and backend availability.")
        token = client.cookies.get("session")
        if not token:
            raise ValueError("Login did not return a user session")
        return token
