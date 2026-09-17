"""Bounded file-object metadata and local DVC storage admission.

Directories, imports, external caches, and pipeline dependency graphs are not
part of this file-object contract. No DVC Python API is used.
"""

from __future__ import annotations

import configparser
import hashlib
import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from agentic_researcher.adapters.dvc.parameters import (
    DvcProjectionError,
    decode_yaml_projection,
    parameter_path,
)
from agentic_researcher.domain import raw_octets_digest


@dataclass(frozen=True, slots=True)
class DvcFileObject:
    path: str
    object_id: str
    size_bytes: int

    @property
    def cache_path(self) -> str:
        return f".dvc/cache/files/md5/{self.object_id[:2]}/{self.object_id[2:]}"


def file_objects(payload: bytes, metadata: str, stage: str | None = None):
    """Project concrete file outputs from one pointer or schema-2 lock file."""
    parameter_path(metadata)
    document = decode_yaml_projection(payload)
    if not isinstance(document, dict):
        raise DvcProjectionError("DVC metadata must be a mapping")
    if stage is None:
        if not metadata.endswith(".dvc") or set(document) != {"outs"}:
            raise DvcProjectionError("only standalone output pointers are supported")
        selected = document
    else:
        if (
            PurePosixPath(metadata).name != "dvc.lock"
            or document.get("schema") != "2.0"
        ):
            raise DvcProjectionError("schema-2 DVC lock metadata is required")
        stages = document.get("stages")
        selected = stages.get(stage) if isinstance(stages, dict) else None
        if not isinstance(selected, dict):
            raise DvcProjectionError("selected stage is absent from lock metadata")
    outs = selected.get("outs")
    if not isinstance(outs, list) or not outs:
        raise DvcProjectionError("one or more cached file outputs are required")
    result = []
    for entry in outs:
        if not isinstance(entry, dict) or not set(entry) <= {
            "path",
            "hash",
            "md5",
            "size",
        }:
            raise DvcProjectionError("unsupported DVC file-object metadata")
        path, oid, size = entry.get("path"), entry.get("md5"), entry.get("size")
        if (
            not isinstance(path, str)
            or not isinstance(oid, str)
            or re.fullmatch(r"[0-9a-f]{32}", oid) is None
            or entry.get("hash", "md5") != "md5"
            or not isinstance(size, str)
            or re.fullmatch(r"0|[1-9][0-9]{0,15}", size) is None
        ):
            raise DvcProjectionError(
                "only exact MD5 file objects with sizes are supported"
            )
        parameter_path(path)
        full_path = str(PurePosixPath(metadata).parent / path)
        parameter_path(full_path)
        result.append(DvcFileObject(full_path, oid, int(size)))
    if len({item.path for item in result}) != len(result):
        raise DvcProjectionError("duplicate DVC output path")
    return tuple(result)


def verify_payload(payload: bytes, obj: DvcFileObject, digest: str | None = None):
    """Verify DVC identity separately from the framework's exact-octet digest."""
    actual = raw_octets_digest(payload)
    if (
        len(payload) != obj.size_bytes
        or hashlib.md5(payload, usedforsecurity=False).hexdigest() != obj.object_id
        or (digest is not None and actual != digest)
    ):
        raise ValueError("DVC object or framework payload identity contradicts bytes")
    return actual


def read_local_remote_object(remote: Path, obj: DvcFileObject) -> bytes:
    """Read one operator-bound local-remote replica with no-follow dirfd IO."""
    root_fd = os.open(remote, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    parent_fd = os.dup(root_fd)
    file_fd = None
    try:
        before_root = os.fstat(root_fd)
        parents = []
        for part in ("files", "md5", obj.object_id[:2]):
            next_fd = os.open(
                part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent_fd
            )
            os.close(parent_fd)
            parent_fd = next_fd
            status = os.fstat(parent_fd)
            parents.append((part, (status.st_dev, status.st_ino, status.st_mode)))
        file_fd = os.open(
            obj.object_id[2:],
            os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
            dir_fd=parent_fd,
        )
        before = os.fstat(file_fd)
        if not stat.S_ISREG(before.st_mode):
            raise ValueError("remote objects must be regular files")
        if before.st_size != obj.size_bytes:
            raise ValueError("remote object size contradicts metadata")
        chunks = []
        total = 0
        while chunk := os.read(file_fd, 65_536):
            total += len(chunk)
            if total > obj.size_bytes:
                raise ValueError("remote object grew during read")
            chunks.append(chunk)
        after = os.fstat(file_fd)
        check_fd = os.dup(root_fd)
        try:
            for part, pinned in parents:
                next_fd = os.open(
                    part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=check_fd
                )
                os.close(check_fd)
                check_fd = next_fd
                status = os.fstat(check_fd)
                if (status.st_dev, status.st_ino, status.st_mode) != pinned:
                    raise ValueError("remote object parent changed during read")
            at_path = os.stat(obj.object_id[2:], dir_fd=check_fd, follow_symlinks=False)
        finally:
            os.close(check_fd)

        def identity(status):
            return (
                status.st_dev,
                status.st_ino,
                status.st_mode,
                status.st_size,
                status.st_mtime_ns,
                status.st_ctime_ns,
            )

        if identity(before) != identity(after) or identity(after) != identity(at_path):
            raise ValueError("remote object changed during read")
        root_at_path = remote.lstat()
        if (before_root.st_dev, before_root.st_ino, before_root.st_mode) != (
            root_at_path.st_dev,
            root_at_path.st_ino,
            root_at_path.st_mode,
        ):
            raise ValueError("local remote root changed during read")
        return b"".join(chunks)
    finally:
        if file_fd is not None:
            os.close(file_fd)
        os.close(parent_fd)
        os.close(root_fd)


def storage_config(payloads: tuple[bytes, ...]):
    """Reject configuration that can redirect local cache or create symlinks."""
    config = configparser.ConfigParser(interpolation=None, strict=True)
    try:
        for payload in payloads:
            config.read_string(payload.decode("utf-8"))
    except configparser.Error as error:
        raise ValueError("malformed DVC storage configuration") from error
    # DVC's documented ConfigObj format quotes remote section names, e.g.
    # ['remote "fixture"']; preserve one unambiguous canonical projection.
    for section in tuple(config.sections()):
        if section != section.lower():
            raise ValueError(
                "only canonical lowercase DVC config sections are supported"
            )
        if len(section) >= 2 and section[0] == section[-1] == "'":
            normalized = section[1:-1]
            if re.fullmatch(
                r'remote "[A-Za-z0-9][A-Za-z0-9._-]{0,127}"', normalized
            ) is None or config.has_section(normalized):
                raise ValueError("ambiguous or unsupported quoted config section")
            config.add_section(normalized)
            for key, value in config.items(section):
                config.set(normalized, key, value)
            config.remove_section(section)
    if config.defaults():
        raise ValueError("DVC default configuration entries are unsupported")
    if config.has_section("cache"):
        if config.has_option("cache", "dir"):
            raise ValueError(
                "external or redirected DVC cache directories are unsupported"
            )
        types = config.get("cache", "type", fallback="copy,reflink").split(",")
        if any(kind.strip() not in {"copy", "reflink"} for kind in types):
            raise ValueError("only copy/reflink materializations are supported")
    return config
