"""Bounded local reads for trusted workspaces. Input names are never paths."""
from dataclasses import dataclass
import errno
import hashlib
import os
from pathlib import Path, PureWindowsPath
import re
import stat

from .failures import FailureSignal
from .verification import Artifact


def safe_name(name, extensions):
    return (type(name) is str and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,119}", name)
            is not None and ".." not in name and not PureWindowsPath(name).is_reserved()
            and Path(name).suffix.lower() in extensions)


def _refuse():
    raise FailureSignal("Expected a regular local file", "UNSAFE_LOCAL_INPUT",
                        "ACCESS_VALIDATION", "local_read")


def _check_entry(info):
    if (stat.S_ISLNK(info.st_mode) or
            getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        _refuse()


def _read(path, limit):
    # Verify the opened file as well as the directory entry. Do not open pipes.
    if path.parent.resolve() != path.parent:
        _refuse()
    for directory in (path.parent.parent, path.parent):
        _check_entry(directory.lstat())
    info = path.lstat()
    _check_entry(info)
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        _refuse()
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    flags |= getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        opened = os.fstat(stream.fileno())
        if (not stat.S_ISREG(opened.st_mode) or opened.st_nlink != 1
                or not os.path.samestat(info, opened)):
            _refuse()
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise FailureSignal("Input exceeds byte limit", "LOCAL_INPUT_TOO_LARGE",
                            "RESOURCE_LIMIT", "local_read")
    if not data or len(data) != opened.st_size:
        raise FailureSignal("Empty or changing input", "UNSTABLE_LOCAL_INPUT",
                            "IO", "local_read")
    return data


def _io_failure(exc):
    win = getattr(exc, "winerror", None)
    condition = None
    if win in (32, 33):
        condition = "sharing_violation"
    elif win is None and exc.errno in (errno.EAGAIN, errno.EBUSY):
        condition = "resource_busy"
    elif win is None and exc.errno == errno.ETIMEDOUT:
        condition = "read_timeout"
    if condition:
        return FailureSignal("Temporary read failure", "TEMPORARY_EXECUTION", "EXECUTION",
                             "execution", {"io_condition": condition}, actions=["retry_temporary"])
    return FailureSignal("Local input unavailable", "LOCAL_READ_DENIED", "IO", "local_read")


@dataclass(frozen=True)
class LocalSource:
    directory: str
    extensions: tuple[str, ...]
    limit: int
    missing_code: str

    def load(self, workspace, name):
        if not safe_name(name, self.extensions):
            _refuse()
        path = workspace.absolute() / self.directory / name
        try:
            data = _read(path, self.limit)
        except FileNotFoundError:
            raise FailureSignal("Local input not found", self.missing_code, "INPUT",
                                "local_read", {"requested": name}) from None
        except OSError as exc:
            raise _io_failure(exc) from None
        except RuntimeError:
            _refuse()
        try:
            text = data.decode("utf-8-sig")
            if "\x00" in text or not text.strip():
                raise ValueError
        except ValueError:
            raise FailureSignal("Expected nonempty UTF-8 text", "INVALID_LOCAL_TEXT",
                                "INPUT", "local_read") from None
        return text, Artifact(path, self.limit, hashlib.sha256(data).hexdigest(), len(data))
