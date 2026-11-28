import json
import fcntl
from contextlib import contextmanager
import os
import tempfile
from pathlib import Path
from uuid import uuid4


class LocalState:
    def __init__(self, directory: Path | None = None) -> None:
        self.directory = directory or Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "remote-connect"
        self.path = self.directory / "credentials.json"

    @contextmanager
    def lock(self):
        if self.directory.is_symlink():
            raise ValueError("CLI configuration directory cannot be a symlink")
        self.directory.mkdir(parents=True, mode=0o700, exist_ok=True)
        descriptor = os.open(self.directory / ".lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        with os.fdopen(descriptor, "w") as stream:
            fcntl.flock(stream, fcntl.LOCK_EX)
            yield

    def read(self) -> dict:
        try:
            descriptor = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW)
        except FileNotFoundError:
            return {"servers": {}}
        with os.fdopen(descriptor) as stream:
            os.fchmod(stream.fileno(), 0o600)
            data = json.load(stream)
        if not isinstance(data, dict) or not isinstance(data.get("servers"), dict):
            raise ValueError(f"Invalid CLI state file: {self.path}")
        return data

    def write(self, data: dict) -> None:
        if self.directory.is_symlink():
            raise ValueError("CLI configuration directory cannot be a symlink")
        self.directory.mkdir(parents=True, mode=0o700, exist_ok=True)
        temporary: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", dir=self.directory, delete=False) as stream:
                temporary = Path(stream.name)
                os.fchmod(stream.fileno(), 0o600)
                json.dump(data, stream)
                stream.flush()
                os.fsync(stream.fileno())
            temporary.replace(self.path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    def credentials(self, backend: str) -> dict | None:
        return self.read()["servers"].get(backend, {}).get("credentials")

    def save_credentials(self, backend: str, credentials: dict) -> None:
        with self.lock():
            data = self.read()
            data["servers"].setdefault(backend, {})["credentials"] = credentials
            self.write(data)

    def forget_credentials(self, backend: str) -> None:
        with self.lock():
            data = self.read()
            server = data["servers"].get(backend, {})
            server.pop("credentials", None)
            self.write(data)

    def projects(self, backend: str, user_id: str) -> list[dict]:
        return self.read()["servers"].get(backend, {}).get("projects", {}).get(user_id, [])

    def project(self, backend: str, user_id: str, target: str, name: str | None = None) -> dict:
        with self.lock():
            data = self.read()
            server = data["servers"].setdefault(backend, {})
            projects = server.setdefault("projects", {}).setdefault(user_id, [])
            directory = Path(target).expanduser()
            if not directory.is_dir():
                matches = [project for project in projects if project["name"] == target]
                if len(matches) != 1:
                    raise ValueError("Use an existing directory or an unambiguous saved project name. Run remote-connect projects to list them.")
                directory = Path(matches[0]["directory"])
            if not directory.is_dir():
                raise ValueError(f"Saved project directory no longer exists: {directory}")
            canonical = str(directory.resolve())
            project = next((item for item in projects if item["directory"] == canonical), None)
            if project is None:
                project = {"id": str(uuid4()), "name": name or directory.resolve().name or "project", "directory": canonical}
                projects.append(project)
            if name:
                project["name"] = name
            self.write(data)
            return project
