import asyncio
import os
import sys
import time
from collections.abc import Awaitable, Callable
from pathlib import Path

from watchfiles import awatch

from cli.filesystem import ReadOnlyFilesystem
from cli.watch_state import RevisionCounter, WatchState


class ProjectWatcher:
    EVENT_BATCH_MS = 50
    IGNORED = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build", ".next", ".cache"}
    EXTENSIONS = {
        ".py", ".js", ".jsx", ".ts", ".tsx", ".go", ".rs", ".java", ".c", ".h", ".cpp",
        ".hpp", ".cs", ".rb", ".php", ".swift", ".kt", ".scala", ".sh", ".sql", ".vue", ".svelte",
    }

    def __init__(
        self,
        filesystem: ReadOnlyFilesystem,
        send: Callable[[dict], Awaitable[None]],
        project_id: str,
        session_id: str,
        debounce_seconds: float = 3,
        idle_seconds: float = 5,
        revisions: RevisionCounter | None = None,
    ) -> None:
        self.filesystem = filesystem
        self.send = send
        self.debounce_seconds = debounce_seconds
        self.state = WatchState(
            project_id,
            session_id,
            debounce_seconds,
            idle_seconds,
            revisions,
        )

    def relative_path(self, path: Path) -> str | None:
        try:
            relative = path.relative_to(self.filesystem.root)
        except ValueError:
            return None
        if any(part in self.IGNORED or part.startswith(".") for part in relative.parts):
            return None
        if relative.suffix.lower() not in self.EXTENSIONS:
            return None
        return relative.as_posix()

    def baseline(self) -> None:
        scanned = 0
        for directory, directories, files in os.walk(self.filesystem.root, followlinks=False):
            directories[:] = [name for name in directories if name not in self.IGNORED and not name.startswith(".")]
            for filename in files:
                scanned += 1
                if scanned > 20000:
                    print("Watch: initial scan limit reached; only bounded code snapshots are tracked.", file=sys.stderr)
                    return
                path = self.relative_path(Path(directory) / filename)
                if path is None:
                    continue
                try:
                    content = self.filesystem.read_file(path)["content"]
                except (OSError, ValueError):
                    continue
                if not self.state.baseline(path, content):
                    print("Watch: snapshot limit reached; additional files will not be tracked.", file=sys.stderr)
                    return

    async def _read(self, path: str) -> tuple[str | None, bool]:
        try:
            return self.filesystem.read_file(path)["content"], True
        except FileNotFoundError:
            return None, True
        except (OSError, ValueError):
            return None, False

    async def _changes(self) -> None:
        async for changes in awatch(
            self.filesystem.root,
            debounce=self.EVENT_BATCH_MS,
            step=50,
        ):
            for _, absolute in sorted(changes, key=lambda item: str(item[1])):
                path = self.relative_path(Path(absolute))
                if path is None:
                    continue
                text, readable = await self._read(path)
                if readable and text is None:
                    await asyncio.sleep(min(self.debounce_seconds, 0.75))
                    text, readable = await self._read(path)
                event = (
                    self.state.changed(path, text, time.monotonic())
                    if readable
                    else self.state.invalidate(path)
                )
                if event:
                    await self.send(event)

    async def _candidates(self) -> None:
        while True:
            await asyncio.sleep(0.25)
            for candidate in self.state.ready(time.monotonic()):
                await self.send(candidate)

    async def run(self) -> None:
        await asyncio.to_thread(self.baseline)
        print("Watch: active (saved files only, idle readiness; function completion is not detected).", flush=True)
        # Propagate delivery failures so the connection resets its review state.
        async with asyncio.TaskGroup() as tasks:
            tasks.create_task(self._changes())
            tasks.create_task(self._candidates())
