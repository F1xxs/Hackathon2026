"""Unprivileged conversion sandbox: Landlock filesystem rules + seccomp network denial.

No fallback runs conversion when either security mechanism is unavailable.
"""

import ctypes
import errno
import json
import os
import sys
from pathlib import Path


def restrict(work: Path) -> None:
    libc = ctypes.CDLL(None, use_errno=True)
    abi = libc.syscall(444, 0, 0, 1)
    if abi < 3:
        raise RuntimeError(
            "Conversion requires Linux Landlock ABI 3+; isolation is unavailable"
        )
    handled = (1 << (16 if abi >= 5 else 15)) - 1

    class Ruleset(ctypes.Structure):
        _fields_ = [("handled_access_fs", ctypes.c_uint64)]

    class PathRule(ctypes.Structure):
        _pack_ = 1
        _fields_ = [("allowed_access", ctypes.c_uint64), ("parent_fd", ctypes.c_int32)]

    ruleset = Ruleset(handled)
    fd = libc.syscall(444, ctypes.byref(ruleset), ctypes.sizeof(ruleset), 0)
    if fd < 0:
        raise OSError(ctypes.get_errno(), "Cannot create conversion filesystem sandbox")
    read = (1 << 0) | (1 << 2) | (1 << 3)
    # Device nodes and executables may not be created in the writable workspace.
    writable = handled & ~((1 << 0) | (1 << 6) | (1 << 11))
    paths = {
        "/usr",
        "/lib",
        "/lib64",
        "/etc/fonts",
        "/etc/libreoffice",
        "/var/lib/libreoffice",
        "/var/cache/fontconfig",
        "/etc/nsswitch.conf",
        "/etc/ssl/openssl.cnf",
        "/etc/ld.so.cache",
        "/etc/passwd",
        "/etc/group",
        sys.prefix,
        sys.base_prefix,
        str(Path(__file__).resolve().parents[2]),
    }
    try:
        for path, access in [(Path(value), read) for value in paths] + [
            (work, writable),
            (Path("/dev/null"), (1 << 1) | (1 << 2)),
            (Path("/dev/urandom"), 1 << 2),
        ]:
            if not path.exists():
                continue
            if not path.is_dir():
                access &= (1 << 0) | (1 << 1) | (1 << 2) | (1 << 14) | (1 << 15)
            parent = os.open(path, os.O_PATH | os.O_CLOEXEC)
            try:
                rule = PathRule(access, parent)
                if libc.syscall(445, fd, 1, ctypes.byref(rule), 0):
                    raise OSError(
                        ctypes.get_errno(), "Cannot install conversion filesystem rule"
                    )
            finally:
                os.close(parent)
        if libc.prctl(38, 1, 0, 0, 0) or libc.syscall(446, fd, 0):
            raise OSError(
                ctypes.get_errno(), "Cannot enforce conversion filesystem sandbox"
            )
    finally:
        os.close(fd)

    seccomp = ctypes.CDLL("libseccomp.so.2", use_errno=True)
    seccomp.seccomp_init.argtypes = [ctypes.c_uint32]
    seccomp.seccomp_init.restype = ctypes.c_void_p
    seccomp.seccomp_syscall_resolve_name.argtypes = [ctypes.c_char_p]
    seccomp.seccomp_rule_add_array.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.c_int,
        ctypes.c_uint,
        ctypes.c_void_p,
    ]
    seccomp.seccomp_load.argtypes = [ctypes.c_void_p]
    seccomp.seccomp_release.argtypes = [ctypes.c_void_p]

    class Compare(ctypes.Structure):
        _fields_ = [
            ("arg", ctypes.c_uint),
            ("op", ctypes.c_uint),
            ("a", ctypes.c_uint64),
            ("b", ctypes.c_uint64),
        ]

    context = seccomp.seccomp_init(0x7FFF0000)  # SCMP_ACT_ALLOW
    deny = 0x00050000 | errno.EPERM
    if not context:
        raise RuntimeError("Cannot create conversion syscall filter")
    try:
        # Unix sockets can be used for private LibreOffice IPC; no outbound connection is allowed.
        comparison = Compare(0, 1, 1, 0)  # socket(domain != AF_UNIX)
        socket = seccomp.seccomp_syscall_resolve_name(b"socket")
        if seccomp.seccomp_rule_add_array(
            context, deny, socket, 1, ctypes.byref(comparison)
        ):
            raise RuntimeError("Cannot restrict conversion sockets")
        for name in (
            "connect",
            "ptrace",
            "process_vm_readv",
            "process_vm_writev",
            "mount",
            "umount2",
            "pivot_root",
            "setns",
            "unshare",
            "bpf",
            "perf_event_open",
            "keyctl",
            "open_by_handle_at",
            "io_uring_setup",
            "init_module",
            "finit_module",
        ):
            number = seccomp.seccomp_syscall_resolve_name(name.encode())
            if number >= 0 and seccomp.seccomp_rule_add_array(
                context, deny, number, 0, None
            ):
                raise RuntimeError("Cannot restrict conversion syscall")
        if seccomp.seccomp_load(context):
            raise RuntimeError("Cannot enforce conversion network restrictions")
    finally:
        seccomp.seccomp_release(context)


if __name__ == "__main__":
    work = Path(sys.argv[1]).resolve()
    try:
        restrict(work)
        from backend.services.render_worker import run

        config = json.loads((work / "config.json").read_text())
        run(work / config["input_name"], work, config)
    except Exception as exc:  # noqa: BLE001 - bounded errors cross the subprocess boundary
        (work / "error.txt").write_text(type(exc).__name__ + ": " + str(exc)[:500])
        raise SystemExit(1) from None
