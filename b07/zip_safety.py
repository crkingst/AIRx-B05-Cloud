"""Storage-aware ZIP preflight for AIRx; no arbitrary expanded-size ceiling."""
import os
import re
import shutil
import stat

ZIP_STORAGE_RESERVE = 128 * 1024 * 1024
LARGE_ARCHIVE_WARNING_BYTES = 180 * 1024 * 1024
MAX_ZIP_ENTRIES = 25000


def available_bytes(path):
    """Return available bytes on the target filesystem, or None if unavailable."""
    target = os.fspath(path or ".")
    if not os.path.isdir(target):
        target = os.path.dirname(target) or "."
    try:
        stats = os.statvfs(target)
        return int(stats.f_bavail) * int(stats.f_frsize)
    except (AttributeError, OSError):
        try:
            return int(shutil.disk_usage(target).free)
        except OSError:
            return None


def inspect_members(members):
    """Reject unsafe paths and links while permitting large expanded archives."""
    if len(members) > MAX_ZIP_ENTRIES:
        raise ValueError("ZIP contains an unusually large number of entries.")
    total_size = 0
    for member in members:
        name = str(getattr(member, "filename", "") or "").replace("\\", "/")
        if not name or "\x00" in name:
            raise ValueError("ZIP contains an invalid file path.")
        if (name.startswith("/") or re.match(r"^[A-Za-z]:", name) or
                any(part == ".." for part in name.split("/"))):
            raise ValueError("ZIP contains an unsafe path.")
        mode = (int(getattr(member, "external_attr", 0) or 0) >> 16) & 0xFFFF
        if stat.S_ISLNK(mode):
            raise ValueError("ZIP contains a symbolic link.")
        size = int(getattr(member, "file_size", 0) or 0)
        if size < 0:
            raise ValueError("ZIP contains an invalid expanded-size value.")
        total_size += size
    return total_size


def require_space(required_bytes, free_bytes, reserve_bytes=ZIP_STORAGE_RESERVE):
    """Check real device capacity, not a fixed archive-size limit."""
    required = int(required_bytes or 0)
    reserve = int(reserve_bytes or 0)
    if required < 0 or reserve < 0:
        raise ValueError("Invalid ZIP storage estimate.")
    if free_bytes is None:
        return False
    free = int(free_bytes)
    if required + reserve > free:
        need_mb = int((required + reserve + 1048575) // 1048576)
        free_mb = int(free // 1048576)
        reserve_mb = int(reserve // 1048576)
        raise ValueError(
            "Not enough free internal storage. This ZIP needs about " +
            str(need_mb) + " MB including AIRx's " + str(reserve_mb) +
            " MB operating reserve; approximately " + str(free_mb) +
            " MB is available. Free device space or choose another storage location."
        )
    return True
