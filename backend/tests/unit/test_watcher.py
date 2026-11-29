import asyncio
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from watchfiles import Change

from backend.schemas.watchdog import CodeChanged
from cli.filesystem import ReadOnlyFilesystem
from cli.watcher import ProjectWatcher


@pytest.mark.anyio
@pytest.mark.parametrize("failure", ["oversize", "binary", "encoding", "symlink", "permission", "budget"])
@pytest.mark.parametrize("stage", ["pending", "deleted", "reviewing_deletion"])
async def test_unavailable_paths_send_invalidation_and_recover(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str, stage: str
) -> None:
    path = tmp_path / "app.py"
    path.write_text("value = 1\n")
    filesystem = ReadOnlyFilesystem(tmp_path)
    send = AsyncMock()
    watcher = ProjectWatcher(filesystem, send, "project", "session")
    try:
        watcher.baseline()
        previous = watcher.state.changed("app.py", "value = 2\n" if stage == "pending" else None, 1)
        assert previous is not None
        if stage == "reviewing_deletion":
            candidates = watcher.state.ready(100)
            assert len(candidates) == 1 and candidates[0]["deleted"]
        if failure == "oversize":
            path.write_bytes(b"x" * (filesystem.MAX_FILE_BYTES + 1))
        if failure == "binary":
            path.write_bytes(b"\x00")
        if failure == "encoding":
            path.write_bytes(b"\xff")
        if failure == "budget":
            watcher.state.MAX_SNAPSHOT_BYTES = len("value = 1\n")
            path.write_text("value = 333\n")
        if failure == "symlink":
            target = tmp_path / "target.py"
            target.write_text("secret")
            path.unlink()
            path.symlink_to(target)

        async def changes(*args, **kwargs):
            yield {(Change.modified, str(path))}

        monkeypatch.setattr("cli.watcher.awatch", changes)
        with monkeypatch.context() as read_patch:
            if failure == "permission":
                def denied(*args, **kwargs):
                    raise PermissionError("unreadable")

                read_patch.setattr(filesystem, "read_file", denied)
            await watcher._changes()

        send.assert_awaited_once()
        event = CodeChanged.model_validate(send.call_args.args[0])
        assert event.path == "app.py"
        assert event.project_id == "project"
        assert event.session_id == "session"
        assert event.revision > previous["revision"]
        assert event.content_hash != previous["content_hash"]
        assert watcher.state.ready(100) == []

        if failure == "symlink":
            path.unlink()
        path.write_text("value = 3\n")
        await watcher._changes()
        restored = CodeChanged.model_validate(send.call_args.args[0])
        assert restored.revision > event.revision
        candidates = watcher.state.ready(float("inf"))
        assert len(candidates) == 1
        assert candidates[0]["content_hash"] == restored.content_hash
    finally:
        filesystem.close()


@pytest.mark.anyio
async def test_invalidation_delivery_failure_escapes_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "app.py"
    path.write_text("value = 1\n")
    filesystem = ReadOnlyFilesystem(tmp_path)
    send = AsyncMock(side_effect=OSError("connection lost"))
    watcher = ProjectWatcher(filesystem, send, "project", "session")

    async def changes(*args, **kwargs):
        path.write_bytes(b"\x00")
        yield {(Change.modified, str(path))}

    monkeypatch.setattr("cli.watcher.awatch", changes)
    try:
        with pytest.raises(ExceptionGroup) as raised:
            await asyncio.wait_for(watcher.run(), timeout=1)
        delivery_errors, unexpected = raised.value.split(OSError)
        assert delivery_errors is not None
        assert unexpected is None
        send.assert_awaited_once()
        assert CodeChanged.model_validate(send.call_args.args[0]).path == "app.py"
        assert watcher.state.ready(float("inf")) == []
    finally:
        filesystem.close()
