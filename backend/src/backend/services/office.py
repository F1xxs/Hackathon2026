"""Minimal stable LibreOfficeKit C ABI, used only inside the conversion sandbox.

Using the embedded engine avoids the desktop launcher's global Unix IPC socket.
ABI: include/LibreOfficeKit/{LibreOfficeKit.h,LibreOfficeKitInit.h} in LibreOffice.
"""

import ctypes
from pathlib import Path

Pointer = ctypes.c_void_p
Destroy = ctypes.CFUNCTYPE(None, Pointer)
Load = ctypes.CFUNCTYPE(Pointer, Pointer, ctypes.c_char_p)
Save = ctypes.CFUNCTYPE(
    ctypes.c_int, Pointer, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p
)


class OfficeClass(ctypes.Structure):
    _fields_ = [("size", ctypes.c_size_t), ("destroy", Destroy), ("load", Load)]


class DocumentClass(ctypes.Structure):
    _fields_ = [("size", ctypes.c_size_t), ("destroy", Destroy), ("save", Save)]


class Office(ctypes.Structure):
    _fields_ = [("methods", ctypes.POINTER(OfficeClass))]


class Document(ctypes.Structure):
    _fields_ = [("methods", ctypes.POINTER(DocumentClass))]


def convert_to_pdf(source: Path, target: Path, profile: Path) -> None:
    program = Path("/usr/lib/libreoffice/program")
    library_path = next(
        (
            path
            for name in ("libmergedlo.so", "libsofficeapp.so")
            if (path := program / name).is_file()
        ),
        None,
    )
    if library_path is None:
        raise ValueError("Install LibreOffice Impress with LibreOfficeKit support")
    library = ctypes.CDLL(str(library_path), mode=ctypes.RTLD_GLOBAL)
    initialize = library.libreofficekit_hook_2
    initialize.argtypes = [ctypes.c_char_p, ctypes.c_char_p]
    initialize.restype = ctypes.POINTER(Office)
    office = initialize(str(program).encode(), profile.as_uri().encode())
    if not office:
        raise ValueError("LibreOfficeKit initialization failed inside the sandbox")
    methods = office.contents.methods.contents
    if methods.size < ctypes.sizeof(OfficeClass):
        raise ValueError("Unsupported LibreOfficeKit office ABI")
    try:
        document = methods.load(office, source.as_uri().encode())
        if not document:
            raise ValueError("LibreOffice could not load this presentation")
        document_methods = ctypes.cast(
            document, ctypes.POINTER(Document)
        ).contents.methods.contents
        if document_methods.size < ctypes.sizeof(DocumentClass):
            raise ValueError("Unsupported LibreOfficeKit document ABI")
        try:
            options = b'{"ExportNotesPages":{"type":"boolean","value":"false"},"ExportHiddenSlides":{"type":"boolean","value":"true"}}'
            if not document_methods.save(
                document, target.as_uri().encode(), b"pdf", options
            ):
                raise ValueError("LibreOffice could not export this presentation")
        finally:
            document_methods.destroy(document)
    finally:
        methods.destroy(office)
