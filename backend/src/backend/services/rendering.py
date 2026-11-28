"""Networkless document conversion with bounded wall time, memory, CPU and output."""

import json
import os
import shutil
import signal
import subprocess
import sys
from contextlib import suppress
from pathlib import Path
from tempfile import TemporaryDirectory

from backend.core.config import Settings

LIMIT_FIELDS = (
    "max_image_pixels",
    "max_image_dimension",
    "preview_dimension",
    "max_document_pages",
    "max_presentation_slides",
    "max_text_chars",
    "max_derived_bytes",
    "conversion_timeout_seconds",
)


def isolated(work: Path, settings: Settings) -> None:
    if not shutil.which("prlimit"):
        raise ValueError(
            "Conversion configuration error: install util-linux; unsandboxed conversion is disabled"
        )
    command = [
        "prlimit",
        f"--as={settings.conversion_memory_bytes}",
        f"--cpu={settings.conversion_timeout_seconds}",
        f"--fsize={settings.max_derived_bytes}",
        "--nofile=128",
        "--nproc=128",
        sys.executable,
        "-m",
        "backend.services.sandbox",
        str(work),
    ]
    environment = {
        "PATH": "/usr/bin:/bin",
        "HOME": str(work / "profile"),
        "PYTHONPATH": str(Path(__file__).resolve().parents[2]),
        "PYTHONDONTWRITEBYTECODE": "1",
        "TMPDIR": str(work),
        "SAL_DISABLE_OPENCL": "1",
    }
    try:
        with (work / "process.log").open("wb") as log:
            process = subprocess.Popen(
                command,
                stdout=log,
                stderr=log,
                env=environment,
                cwd=work,
                start_new_session=True,
                umask=0o077,
            )
            try:
                process.wait(timeout=settings.conversion_timeout_seconds + 5)
            finally:
                # Reap converter descendants even if the main process failed early.
                with suppress(ProcessLookupError):
                    os.killpg(process.pid, signal.SIGKILL)
                process.wait()
        if process.returncode:
            error = (
                (work / "error.txt").read_text()[:500]
                if (work / "error.txt").exists()
                else "Sandbox unavailable or conversion dependency failed. Check Landlock, libseccomp and LibreOffice installation."
            )
            raise ValueError("Conversion failed: " + error)
    except subprocess.TimeoutExpired as exc:
        # Kill the entire bounded converter process group, including LibreOffice children.
        raise ValueError("Document conversion exceeded its time limit") from exc


def render(
    path: Path, filename: str, destination: Path, settings: Settings
) -> list[dict]:
    destination.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="material-render-") as directory:
        work = Path(directory)
        input_name = "input" + Path(filename).suffix.lower()
        shutil.copyfile(path, work / input_name)
        config = {name: getattr(settings, name) for name in LIMIT_FIELDS}
        config["input_name"] = input_name
        (work / "config.json").write_text(json.dumps(config))
        isolated(work, settings)
        units = json.loads((work / "result.json").read_text())
        for unit in units:
            for name in [unit["image_name"], *unit["embedded_images"]]:
                if Path(name).name != name:
                    raise ValueError("Unsafe converter output")
                temporary = destination / (name + ".tmp")
                shutil.copyfile(work / name, temporary)
                os.replace(temporary, destination / name)
        return units
