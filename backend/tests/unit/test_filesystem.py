import os
import tempfile
import unittest
from pathlib import Path

from cli.filesystem import ReadOnlyFilesystem
from cli.main import websocket_url


class FilesystemTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name) / "project"
        self.root.mkdir()
        self.outside = Path(self.temporary.name) / "secret.txt"
        self.outside.write_text("outside secret")
        (self.root / "app.py").write_text("first line\nneedle here\n")
        self.filesystem = ReadOnlyFilesystem(self.root)
        self.addCleanup(self.temporary.cleanup)
        self.addCleanup(self.filesystem.close)

    def test_read_list_and_search(self) -> None:
        self.assertEqual(
            self.filesystem.read_file("app.py")["content"], "first line\nneedle here\n"
        )
        self.assertIn(
            {"name": "app.py", "type": "file"},
            self.filesystem.list_directory()["entries"],
        )
        self.assertEqual(
            self.filesystem.search_files("needle")["matches"],
            [
                {"path": "app.py", "line": 2, "text": "needle here"},
            ],
        )
        self.assertEqual(
            (self.root / "app.py").read_text(), "first line\nneedle here\n"
        )

    def test_absolute_and_parent_paths_are_blocked(self) -> None:
        for path in (str(self.outside), "../secret.txt", "nested/../../secret.txt"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.filesystem.read_file(path)
        with self.assertRaises(ValueError):
            self.filesystem.list_directory("..")
        with self.assertRaises(ValueError):
            self.filesystem.search_files("secret", "..")

    def test_symlink_files_and_directories_are_blocked(self) -> None:
        (self.root / "escape.txt").symlink_to(self.outside)
        (self.root / "escape-dir").symlink_to(
            self.outside.parent, target_is_directory=True
        )
        (self.root / "internal.txt").symlink_to(self.root / "app.py")
        for path in ("escape.txt", "escape-dir/secret.txt", "internal.txt"):
            with self.subTest(path=path), self.assertRaises(OSError):
                self.filesystem.read_file(path)
        self.assertEqual(self.filesystem.search_files("outside secret")["matches"], [])

    def test_fifo_binary_and_oversized_files_are_rejected(self) -> None:
        os.mkfifo(self.root / "pipe")
        (self.root / "binary").write_bytes(b"\x00binary")
        (self.root / "large").write_bytes(b"a" * (self.filesystem.MAX_FILE_BYTES + 1))
        for path in ("pipe", "binary", "large", "."):
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.filesystem.read_file(path)

    def test_listing_and_search_are_bounded(self) -> None:
        self.filesystem.MAX_ENTRIES = 1
        (self.root / "other.py").write_text("needle\nneedle\n")
        self.assertTrue(self.filesystem.list_directory()["truncated"])
        self.filesystem.MAX_MATCHES = 1
        result = self.filesystem.search_files("needle")
        self.assertTrue(result["truncated"])
        self.assertEqual(len(result["matches"]), 1)

    def test_reads_current_content_on_each_call(self) -> None:
        self.filesystem.read_file("app.py")
        (self.root / "app.py").write_text("updated")
        self.assertEqual(self.filesystem.read_file("app.py")["content"], "updated")

    def test_remote_connections_require_tls(self) -> None:
        self.assertEqual(
            websocket_url("http://127.0.0.1:8000"),
            "ws://127.0.0.1:8000/api/remote-connect/connect",
        )
        self.assertEqual(
            websocket_url("https://example.com"),
            "wss://example.com/api/remote-connect/connect",
        )
        for url in (
            "http://example.com",
            "https://user:password@example.com",
            "https://example.com?token=secret",
        ):
            with self.subTest(url=url), self.assertRaises(ValueError):
                websocket_url(url)
