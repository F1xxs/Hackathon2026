import os
import stat
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
from typing import Any


class ReadOnlyFilesystem:
    MAX_FILE_BYTES = 128 * 1024
    MAX_ENTRIES = 200
    MAX_SEARCH_ENTRIES = 2000
    MAX_SEARCH_BYTES = 8 * 1024 * 1024
    MAX_MATCHES = 100

    def __init__(self, root: Path) -> None:
        if os.name != "posix":
            raise ValueError("Directory confinement currently requires macOS or Linux")
        self.root = root.resolve(strict=True)
        self._root_fd = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY)

    def close(self) -> None:
        os.close(self._root_fd)

    @contextmanager
    def _open(self, path: str, directory: bool = False) -> Generator[int, None, None]:
        relative = PurePosixPath(path)
        if not path or relative.is_absolute() or ".." in relative.parts or "\x00" in path:
            raise ValueError("Use a relative path inside the connected directory")

        # Walk from a pinned directory descriptor; never follow symlinks during a read.
        descriptor = os.dup(self._root_fd)
        try:
            for index, part in enumerate(relative.parts):
                flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
                if directory or index < len(relative.parts) - 1:
                    flags |= os.O_DIRECTORY
                child = os.open(part, flags, dir_fd=descriptor)
                os.close(descriptor)
                descriptor = child
            yield descriptor
        finally:
            os.close(descriptor)

    def list_directory(self, path: str = ".") -> dict[str, Any]:
        entries = []
        with (
            self._open(path, directory=True) as descriptor,
            os.scandir(descriptor) as scan,
        ):
            for entry in scan:
                if len(entries) == self.MAX_ENTRIES:
                    return {"entries": entries, "truncated": True}
                kind = "other"
                if entry.is_symlink():
                    kind = "symlink"
                elif entry.is_dir(follow_symlinks=False):
                    kind = "directory"
                elif entry.is_file(follow_symlinks=False):
                    kind = "file"
                entries.append({"name": entry.name, "type": kind})
        return {"entries": entries, "truncated": False}

    def read_file(self, path: str) -> dict[str, str]:
        with self._open(path) as descriptor:
            if not stat.S_ISREG(os.fstat(descriptor).st_mode):
                raise ValueError("Only regular files can be read")
            with os.fdopen(os.dup(descriptor), "rb") as source:
                data = source.read(self.MAX_FILE_BYTES + 1)
        if len(data) > self.MAX_FILE_BYTES:
            raise ValueError(f"File exceeds the {self.MAX_FILE_BYTES}-byte read limit")
        if b"\x00" in data:
            raise ValueError("Binary files cannot be read")
        return {"path": path, "content": data.decode("utf-8")}

    def search_files(self, query: str, path: str = ".") -> dict[str, Any]:
        matches = []
        pending = [PurePosixPath(path)]
        scanned = 0
        read_bytes = 0
        while pending:
            directory = pending.pop()
            with (
                self._open(str(directory), directory=True) as descriptor,
                os.scandir(descriptor) as scan,
            ):
                for entry in scan:
                    scanned += 1
                    if scanned > self.MAX_SEARCH_ENTRIES:
                        return {"matches": matches, "truncated": True}
                    child = directory / entry.name
                    if entry.is_symlink():
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        pending.append(child)
                        continue
                    if not entry.is_file(follow_symlinks=False):
                        continue
                    read_bytes += min(
                        entry.stat(follow_symlinks=False).st_size,
                        self.MAX_FILE_BYTES + 1,
                    )
                    if read_bytes > self.MAX_SEARCH_BYTES:
                        return {"matches": matches, "truncated": True}
                    try:
                        content = self.read_file(str(child))["content"]
                    except (OSError, ValueError):
                        continue
                    for number, line in enumerate(content.splitlines(), 1):
                        if query not in line:
                            continue
                        matches.append({"path": str(child), "line": number, "text": line[:500]})
                        if len(matches) == self.MAX_MATCHES:
                            return {"matches": matches, "truncated": True}
        return {"matches": matches, "truncated": False}
