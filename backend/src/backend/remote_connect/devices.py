import hashlib
import secrets
from datetime import timedelta
from urllib.parse import urlencode

from backend.core.helpers import ApiError, now, uid
from backend.db.database import Database


class DeviceService:
    def __init__(self, database: Database, web_url: str) -> None:
        self.database = database
        self.web_url = web_url.rstrip("/")

    def start(self, name: str) -> dict:
        device_code = secrets.token_urlsafe(32)
        user_code = secrets.token_hex(4).upper()
        with self.database.connection() as conn:
            conn.execute("DELETE FROM remote_device_requests WHERE expires_at<=now()")
            conn.execute(
                "INSERT INTO remote_device_requests(device_hash,user_code,name,expires_at) VALUES (%s,%s,%s,%s)",
                (hashlib.sha256(device_code.encode()).hexdigest(), user_code, name, now() + timedelta(minutes=10)),
            )
        return {
            "device_code": device_code, "user_code": user_code,
            "verification_uri": self.web_url + "/#/connect?" + urlencode({"code": user_code}),
            "expires_in": 600, "interval": 3,
        }

    def details(self, user_code: str) -> dict:
        with self.database.connection() as conn:
            row = conn.execute(
                "SELECT name,user_code FROM remote_device_requests WHERE user_code=%s AND expires_at>now() AND approved IS NULL",
                (user_code,),
            ).fetchone()
        if row is None:
            raise ApiError(404, "pairing_unavailable", "This approval link expired or has already been used. Restart the CLI to get a new link.")
        return row

    def approve(self, user_code: str, user_id: str, approved: bool) -> None:
        with self.database.connection() as conn:
            row = conn.execute(
                """UPDATE remote_device_requests SET user_id=%s,approved=%s
                WHERE user_code=%s AND expires_at>now() AND approved IS NULL RETURNING user_code""",
                (user_id, approved, user_code),
            ).fetchone()
        if row is None:
            raise ApiError(409, "pairing_unavailable", "This approval link expired or has already been used. Restart the CLI to get a new link.")

    def poll(self, device_code: str) -> dict:
        with self.database.connection() as conn:
            row = conn.execute(
                "SELECT * FROM remote_device_requests WHERE device_hash=%s FOR UPDATE",
                (hashlib.sha256(device_code.encode()).hexdigest(),),
            ).fetchone()
            if row is None or row["expires_at"] <= now():
                raise ApiError(410, "pairing_expired", "The approval request expired. Run the CLI again.")
            if row["approved"] is None:
                return {"status": "pending"}
            if not row["approved"]:
                raise ApiError(403, "pairing_denied", "The connection request was declined in the browser.")
            token = secrets.token_urlsafe(48)
            device_id = uid("device")
            expires = now() + timedelta(days=90)
            conn.execute(
                "INSERT INTO remote_devices(id,user_id,name,token_hash,expires_at) VALUES (%s,%s,%s,%s,%s)",
                (device_id, row["user_id"], row["name"], hashlib.sha256(token.encode()).hexdigest(), expires),
            )
            conn.execute("DELETE FROM remote_device_requests WHERE device_hash=%s", (row["device_hash"],))
            return {
                "status": "approved", "token": token, "user_id": row["user_id"],
                "device_id": device_id, "expires_at": expires.isoformat(),
            }
