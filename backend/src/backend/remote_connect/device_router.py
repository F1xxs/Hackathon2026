from fastapi import APIRouter, Request, Response
from pydantic import Field
from starlette.concurrency import run_in_threadpool

from backend.api.accounts import CurrentUser, Input, public_user, rate_limit
from backend.core.helpers import ApiError, database
from backend.remote_connect.auth import authenticate_user
from backend.remote_connect.devices import DeviceService

router = APIRouter(prefix="/api/remote-connect/device", tags=["remote-connect"])


class StartDevice(Input):
    name: str = Field(min_length=1, max_length=200)


class PollDevice(Input):
    device_code: str = Field(min_length=20, max_length=200)


class ApproveDevice(Input):
    user_code: str = Field(pattern=r"^[A-F0-9]{8}$")
    approved: bool = True


def service(request: Request) -> DeviceService:
    return DeviceService(database(request), request.app.state.settings.remote_connect_web_url)


@router.post("/start")
def start(body: StartDevice, request: Request) -> dict:
    rate_limit(request)
    return service(request).start(body.name)


@router.post("/poll")
def poll(body: PollDevice, request: Request) -> dict:
    return service(request).poll(body.device_code)


@router.get("/requests/{user_code}")
def details(user_code: str, request: Request, user: CurrentUser) -> dict:
    rate_limit(request)
    return service(request).details(user_code)


@router.post("/approve", status_code=204)
def approve(body: ApproveDevice, request: Request, user: CurrentUser) -> None:
    rate_limit(request)
    service(request).approve(body.user_code, user["id"], body.approved)


@router.get("/me")
async def me(request: Request) -> dict:
    user = await authenticate_user(request)
    return {"user": public_user(user), "device_id": user.get("device_id")}


@router.post("/logout", status_code=204)
async def logout(request: Request) -> Response:
    user = await authenticate_user(request)
    device_id = user.get("device_id")
    if not device_id:
        raise ApiError(400, "not_device_token", "Use browser logout to revoke a browser session.")

    def revoke() -> None:
        with database(request).connection() as conn:
            conn.execute("DELETE FROM remote_devices WHERE id=%s AND user_id=%s", (device_id, user["id"]))

    await run_in_threadpool(revoke)
    registry = request.app.state.connections
    for connection in registry.connections_for_device(device_id):
        registry.remove(connection.info.id, connection)
        if connection.disconnect:
            await connection.disconnect()
    return Response(status_code=204)
