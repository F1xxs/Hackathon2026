import hashlib

from starlette.requests import HTTPConnection


def session_user(connection: HTTPConnection, token: str) -> dict | None:
    if not token:
        return None
    with connection.app.state.knowledge.database.connection() as conn:
        return conn.execute(
            """SELECT u.*, s.csrf_token,s.expires_at,s.token_hash FROM app_sessions s
            JOIN app_users u ON u.id=s.user_id WHERE token_hash=%s AND expires_at>now()""",
            (hashlib.sha256(token.encode()).hexdigest(),),
        ).fetchone()
