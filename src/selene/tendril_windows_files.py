"""Handle-relative NTFS primitives for owned temporary workspaces, not a tool API.

No import opens handles or config. Single leaf names only; no arbitrary traversal.
The trusted host chooses a temporary allocator parent, never an HTTP payload.
"""
from __future__ import annotations

import ctypes as C
from ctypes import wintypes as W
from dataclasses import asdict, dataclass, field
import json
import os
from pathlib import Path
import re
import tempfile
from uuid import uuid4

from .tendril_registry import MAX_TEXT_BYTES, TendrilPrototypeError


class FileBoundaryError(TendrilPrototypeError):
    pass


NATIVE_FAILURE_CODES = frozenset({'windows_ntfs_backend_required', 'invalid_native_name',
    'single_leaf_required', 'target_missing', 'access_denied', 'target_busy', 'workspace_not_empty',
    'native_operation_failed', 'target_exists', 'target_type_mismatch', 'native_open_failed',
    'closed_handle', 'unsupported_file_object', 'single_link_required', 'file_byte_limit',
    'short_write_without_progress', 'trusted_local_temporary_parent_required',
    'owned_workspace_binding_required', 'workspace_identity_changed'})


@dataclass(frozen=True, slots=True)
class FileSnapshot:
    volume: int
    file_id: str
    created: int
    written: int
    changed: int
    links: int
    size: int

    def same_object(self, other: FileSnapshot) -> bool:
        return (self.volume, self.file_id, self.created) == (other.volume, other.file_id, other.created)

    def to_json(self) -> str:
        return json.dumps(asdict(self), sort_keys=True, separators=(',', ':'))

    @classmethod
    def from_json(cls, text: str) -> FileSnapshot:
        return cls(**json.loads(text))


@dataclass(frozen=True, slots=True)
class WorkspaceBinding:
    parent: str = field(repr=False)
    name: str
    snapshot: FileSnapshot

    @property
    def scope_id(self) -> str:
        return self.name

    @property
    def resource_key(self) -> str:
        return f'{self.snapshot.volume}:{self.snapshot.file_id}:{self.snapshot.created}'


class _Unicode(C.Structure):
    _fields_ = [('Length', W.USHORT), ('MaximumLength', W.USHORT), ('Buffer', C.c_void_p)]


class _Attributes(C.Structure):
    _fields_ = [('Length', W.ULONG), ('RootDirectory', W.HANDLE), ('ObjectName', C.POINTER(_Unicode)),
                ('Attributes', W.ULONG), ('SecurityDescriptor', C.c_void_p), ('SecurityQualityOfService', C.c_void_p)]


class _IOUnion(C.Union):
    _fields_ = [('Status', W.LONG), ('Pointer', C.c_void_p)]


class _IOStatus(C.Structure):
    _fields_ = [('result', _IOUnion), ('Information', C.c_size_t)]


class _IdInfo(C.Structure):
    _fields_ = [('Volume', C.c_ulonglong), ('Id', C.c_ubyte * 16)]


class _BasicInfo(C.Structure):
    _fields_ = [('Created', C.c_longlong), ('Accessed', C.c_longlong), ('Written', C.c_longlong),
                ('Changed', C.c_longlong), ('Attributes', W.DWORD)]


class _StandardInfo(C.Structure):
    _fields_ = [('Allocation', C.c_longlong), ('Size', C.c_longlong), ('Links', W.DWORD),
                ('DeletePending', C.c_ubyte), ('Directory', C.c_ubyte)]


def _leaf(name: str) -> None:
    if not isinstance(name, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,95}', name):
        raise FileBoundaryError('single_leaf_required')
    if '..' in name or name.endswith('.') or name.split('.')[0].upper() in {
            'CON', 'PRN', 'AUX', 'NUL', *(f'COM{i}' for i in range(10)), *(f'LPT{i}' for i in range(10))}:
        raise FileBoundaryError('single_leaf_required')


class _WindowsAPI:
    def __init__(self):
        if os.name != 'nt':
            raise FileBoundaryError('windows_ntfs_backend_required')
        self.nt = C.WinDLL('ntdll')
        self.kernel = C.WinDLL('kernel32', use_last_error=True)
        self.nt.NtCreateFile.argtypes = [C.POINTER(W.HANDLE), W.ULONG, C.POINTER(_Attributes),
            C.POINTER(_IOStatus), C.c_void_p, W.ULONG, W.ULONG, W.ULONG, W.ULONG, C.c_void_p, W.ULONG]
        self.nt.NtCreateFile.restype = W.LONG
        signatures = {
            'CloseHandle': ([W.HANDLE], W.BOOL),
            'GetFileInformationByHandleEx': ([W.HANDLE, C.c_int, C.c_void_p, W.DWORD], W.BOOL),
            'SetFileInformationByHandle': ([W.HANDLE, C.c_int, C.c_void_p, W.DWORD], W.BOOL),
            'SetFilePointerEx': ([W.HANDLE, C.c_longlong, C.c_void_p, W.DWORD], W.BOOL),
            'ReadFile': ([W.HANDLE, C.c_void_p, W.DWORD, C.POINTER(W.DWORD), C.c_void_p], W.BOOL),
            'WriteFile': ([W.HANDLE, C.c_void_p, W.DWORD, C.POINTER(W.DWORD), C.c_void_p], W.BOOL),
            'FlushFileBuffers': ([W.HANDLE], W.BOOL),
            'GetVolumeInformationByHandleW': ([W.HANDLE, W.LPWSTR, W.DWORD, C.POINTER(W.DWORD),
                C.POINTER(W.DWORD), C.POINTER(W.DWORD), W.LPWSTR, W.DWORD], W.BOOL),
        }
        for name, (arguments, result) in signatures.items():
            fn = getattr(self.kernel, name)
            fn.argtypes, fn.restype = arguments, result

    def check(self, success) -> None:
        if not success:
            # Fixed classes only; never let Windows format a private pathname.
            code = C.get_last_error()
            reason = {2: 'target_missing', 3: 'target_missing', 5: 'access_denied',
                      32: 'target_busy', 145: 'workspace_not_empty'}.get(code, 'native_operation_failed')
            raise FileBoundaryError(reason)

    def open(self, name: str, *, root=None, create=False, directory=False, delete=False, write=False):
        if root is not None:
            _leaf(name)
        buffer = C.create_unicode_buffer(name)
        length = len(name.encode('utf-16-le'))
        if length > 65_532 or '\x00' in name:
            raise FileBoundaryError('invalid_native_name')
        text = _Unicode(length, length + 2, C.cast(buffer, C.c_void_p))
        attrs = _Attributes(C.sizeof(_Attributes), root, C.pointer(text), 0x40, None, None)
        result, status = W.HANDLE(), _IOStatus()
        # SYNCHRONIZE | READ_ATTRIBUTES | READ_DATA/LIST_DIRECTORY
        access = 0x00100081 | (0x00010000 if delete else 0)
        if write:
            access |= 0x00000116  # WRITE_DATA/ADD_FILE, APPEND/ADD_SUBDIRECTORY, WRITE_ATTRIBUTES
        options = 0x20  # synchronous non-alert I/O
        if create and directory:
            options |= 0x1  # creation must produce a directory, never open an existing leaf
        else:
            options |= 0x00200000  # open the reparse object itself, not its target
            if not directory:
                options |= 0x40  # non-directory file
        if create and write and not directory:
            options |= 0x2  # write-through
        sharing = 1  # both root and files deny competing write/delete opens
        code = self.nt.NtCreateFile(C.byref(result), access, C.byref(attrs), C.byref(status), None,
                                    0x80, sharing, 2 if create else 1, options, None, 0)
        if code < 0:
            reason = {0xC0000035: 'target_exists', 0xC0000034: 'target_missing',
                      0xC000003A: 'target_missing', 0xC0000043: 'target_busy',
                      0xC0000022: 'access_denied', 0xC00000BA: 'target_type_mismatch'}.get(code & 0xFFFFFFFF, 'native_open_failed')
            raise FileBoundaryError(reason)
        handle = NativeHandle(self, result.value)
        try:
            handle.snapshot(directory=directory)
            return handle
        except BaseException:
            handle.close()
            raise


class NativeHandle:
    def __init__(self, api: _WindowsAPI, value: int):
        self.api, self.value = api, value

    def __enter__(self):
        self.require_open()
        return self

    def __exit__(self, *_):
        self.close()

    def require_open(self):
        if self.value is None:
            raise FileBoundaryError('closed_handle')

    def close(self):
        if self.value is not None:
            value, self.value = self.value, None
            self.api.check(self.api.kernel.CloseHandle(value))

    def snapshot(self, *, directory=False) -> FileSnapshot:
        self.require_open()
        identity, basic, standard = _IdInfo(), _BasicInfo(), _StandardInfo()
        for kind, data in ((18, identity), (0, basic), (1, standard)):
            self.api.check(self.api.kernel.GetFileInformationByHandleEx(self.value, kind, C.byref(data), C.sizeof(data)))
        if basic.Attributes & 0x400 or bool(standard.Directory) != directory or standard.DeletePending:
            raise FileBoundaryError('unsupported_file_object')
        if not directory and standard.Links != 1:
            raise FileBoundaryError('single_link_required')
        return FileSnapshot(identity.Volume, bytes(identity.Id).hex(), basic.Created, basic.Written,
                            basic.Changed, standard.Links, standard.Size)

    def read(self) -> bytes:
        self.require_open()
        self.api.check(self.api.kernel.SetFilePointerEx(self.value, 0, None, 0))
        limit = MAX_TEXT_BYTES + 1
        result = bytearray()
        while len(result) < limit:
            buffer, count = C.create_string_buffer(min(8192, limit - len(result))), W.DWORD()
            self.api.check(self.api.kernel.ReadFile(self.value, buffer, len(buffer), C.byref(count), None))
            if not count.value:
                break
            result.extend(buffer.raw[:count.value])
        if len(result) > MAX_TEXT_BYTES:
            raise FileBoundaryError('file_byte_limit')
        return bytes(result)

    def write_new(self, raw: bytes):
        self.require_open()
        if len(raw) > MAX_TEXT_BYTES:
            raise FileBoundaryError('file_byte_limit')
        offset = 0
        while offset < len(raw):
            chunk = raw[offset:offset + 8192]
            count, buffer = W.DWORD(), C.create_string_buffer(chunk)
            self.api.check(self.api.kernel.WriteFile(self.value, buffer, len(chunk), C.byref(count), None))
            if count.value <= 0 or count.value > len(chunk):
                raise FileBoundaryError('short_write_without_progress')
            offset += count.value
        self.api.check(self.api.kernel.FlushFileBuffers(self.value))

    def mark_deleted(self):
        self.require_open()
        disposition = C.c_ubyte(1)
        self.api.check(self.api.kernel.SetFileInformationByHandle(self.value, 4, C.byref(disposition), C.sizeof(disposition)))


class OwnedWorkspace:
    """Host-owned binding to a new random NTFS temporary root. Not payload data."""

    def __init__(self, handle: NativeHandle, binding: WorkspaceBinding):
        self._handle, self.binding = handle, binding

    @staticmethod
    def _parent(parent: Path | None):
        api = _WindowsAPI()
        temporary = Path(tempfile.gettempdir()).resolve(strict=True)
        selected = (parent or temporary).resolve(strict=True)
        if not selected.is_relative_to(temporary) or not re.match(r'^[A-Za-z]:\\', str(selected)):
            raise FileBoundaryError('trusted_local_temporary_parent_required')
        handle = api.open('\\??\\' + str(selected), directory=True)
        try:
            fs = C.create_unicode_buffer(32)
            api.check(api.kernel.GetVolumeInformationByHandleW(handle.value, None, 0, None, None, None, fs, len(fs)))
            if fs.value != 'NTFS':
                raise FileBoundaryError('windows_ntfs_backend_required')
            return api, handle, selected
        except BaseException:
            handle.close()
            raise

    @classmethod
    def create(cls, parent: Path | None = None):
        api, parent_handle, selected = cls._parent(parent)
        try:
            name = 'selene-tendril-' + uuid4().hex
            root = api.open(name, root=parent_handle.value, create=True, directory=True, delete=True, write=True)
            try:
                return cls(root, WorkspaceBinding(str(selected), name, root.snapshot(directory=True)))
            except BaseException:
                root.close()
                raise
        finally:
            parent_handle.close()

    @classmethod
    def reopen(cls, binding: WorkspaceBinding):
        if type(binding) is not WorkspaceBinding or not re.fullmatch(r'selene-tendril-[a-f0-9]{32}', binding.name):
            raise FileBoundaryError('owned_workspace_binding_required')
        api, parent, _ = cls._parent(Path(binding.parent))
        try:
            root = api.open(binding.name, root=parent.value, directory=True, delete=True, write=True)
            try:
                if not root.snapshot(directory=True).same_object(binding.snapshot):
                    raise FileBoundaryError('workspace_identity_changed')
                return cls(root, binding)
            except BaseException:
                root.close()
                raise
        finally:
            parent.close()

    @property
    def path_for_host(self) -> Path:
        """For trusted-host display/tests only; never used for artifact operations."""
        return Path(self.binding.parent) / self.binding.name

    def open_file(self, name: str, *, create=False, delete=False) -> NativeHandle:
        self._handle.require_open()
        return self._handle.api.open(name, root=self._handle.value, create=create, delete=delete, write=create)

    def remove_if_empty(self):
        # No pathname recursion: Windows itself refuses disposition on a nonempty directory.
        self._handle.snapshot(directory=True)
        self._handle.mark_deleted()
        self.close()

    def close(self):
        self._handle.close()

    def __enter__(self):
        self._handle.require_open()
        return self

    def __exit__(self, *_):
        self.close()
