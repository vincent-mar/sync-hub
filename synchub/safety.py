"""Read-only planning and guarded publication for local add-only Copy."""

from contextlib import contextmanager
from dataclasses import dataclass
from fnmatch import fnmatchcase
from hashlib import sha256
import os
from pathlib import Path
import re
import stat
import sys
import unicodedata


class Blocked(Exception):
    """Stable, localizable failure code."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Root:
    path: str
    device: int
    inode: int


@dataclass(frozen=True)
class Entry:
    path: str
    size: int
    digest: str
    disposition: str


# Apple File Provider flags and Windows offline/recall attributes.
DATALESS = 0x40000000
OFFLINE_OR_RECALL = 0x1000 | 0x40000 | 0x400000
REPARSE = 0x400
PROTECTED = {
    ".aws", ".azure", ".codex", ".copilot", ".cursor", ".gemini", ".git", ".gnupg",
    ".kube", ".openai", ".ssh", ".stfolder", ".stversions", ".syncthing", ".venv",
    "__pycache__", "cache", "caches", "credentials", "keychains", "node_modules",
}
PROTECTED_GLOBS = (
    ".env*", "*.key", "*.p12", "*.pem", "*.pfx", "api_key*", "apikey*",
    "auth.json", "credentials.*", "id_ecdsa*", "id_ed25519*", "id_rsa*",
    "rclone.conf*", "secrets.*", "token.json", "tokens.json",
)
DEFAULT_EXCLUDES = ("*.tmp", "*.part", "*.swp", ".ds_store", "~$*")
SECRET = re.compile(
    rb"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----|"
    rb"(?:sk-[a-z0-9_-]{16,}|gh[pousr]_[a-z0-9]{24,}|AKIA[A-Z0-9]{16})|"
    rb"""["']?(?:api[_-]?key|access[_-]?token|refresh[_-]?token|client[_-]?secret)["']?"""
    rb"""\s*[:=]\s*["']?[a-z0-9_-]{12,}""",
    re.IGNORECASE,
)


def name_key(value):
    return unicodedata.normalize("NFC", value).casefold()


def protected(component):
    name = name_key(component)
    return name in PROTECTED or any(fnmatchcase(name, rule) for rule in PROTECTED_GLOBS)


def offline(metadata):
    return bool(
        getattr(metadata, "st_flags", 0) & DATALESS
        or getattr(metadata, "st_file_attributes", 0) & OFFLINE_OR_RECALL
    )


def verify_metadata(metadata):
    if offline(metadata):
        raise Blocked("offline_file")
    if stat.S_ISLNK(metadata.st_mode) or getattr(metadata, "st_file_attributes", 0) & REPARSE:
        raise Blocked("linked_path")


def local_root(value, *, endpoint=True):
    path = Path(value).expanduser()
    if not path.is_absolute() or ".." in path.parts:
        raise Blocked("invalid_path")
    # Stock macOS aliases only. User-controlled links are rejected below.
    if sys.platform == "darwin":
        if len(path.parts) > 1 and path.parts[1] in {"tmp", "var"}:
            path = Path("/private").joinpath(*path.parts[1:])
    if endpoint:
        top = name_key(path.parts[1]) if len(path.parts) > 1 else ""
        dangerous = {"applications", "bin", "dev", "etc", "library", "proc", "sbin", "sys", "system", "usr"}
        if path == Path.home() or len(path.parts) < 3 or top in dangerous or any(protected(part) for part in path.parts[1:]):
            raise Blocked("unsafe_root")
    try:
        for parent in (*reversed(path.parents), path):
            verify_metadata(parent.lstat())
        canonical = path.resolve(strict=True)
        metadata = canonical.stat()
    except FileNotFoundError as exc:
        raise Blocked("unavailable_path") from exc
    except PermissionError as exc:
        raise Blocked("permission_denied") from exc
    if not stat.S_ISDIR(metadata.st_mode):
        raise Blocked("invalid_path")
    if not os.access(canonical, os.R_OK | os.X_OK):
        raise Blocked("permission_denied")
    return Root(str(canonical), metadata.st_dev, metadata.st_ino)


def disjoint(*roots):
    paths = [tuple(name_key(part) for part in Path(root.path).parts) for root in roots]
    for index, left in enumerate(paths):
        for right in paths[index + 1:]:
            overlap = min(len(left), len(right))
            if left[:overlap] == right[:overlap]:
                raise Blocked("overlapping_path")


def verify_root(root):
    if local_root(root.path, endpoint=False) != root:
        raise Blocked("changed_root")


def relative_parts(relative):
    parts = relative.split("/")
    if any(part in {"", ".", ".."} or "\\" in part or "\x00" in part for part in parts):
        raise Blocked("invalid_name")
    try:
        encoded = relative.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise Blocked("invalid_name") from exc
    if SECRET.search(encoded):
        raise Blocked("protected_content")
    return parts


def fingerprint(path, metadata, *, check_secrets, dir_fd=None):
    verify_metadata(metadata)
    if not stat.S_ISREG(metadata.st_mode):
        raise Blocked("unsupported_file")
    digest = sha256()
    tail = b""
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(path, flags, dir_fd=dir_fd), "rb") as stream:
        if stat_key(os.fstat(stream.fileno())) != stat_key(metadata):
            raise Blocked("changed_file")
        while block := stream.read(256 * 1024):
            if check_secrets and SECRET.search(tail + block):
                raise Blocked("protected_content")
            digest.update(block)
            tail = block[-512:]
        if stat_key(os.fstat(stream.fileno())) != stat_key(metadata):
            raise Blocked("changed_file")
    return digest.hexdigest()


def stat_key(metadata):
    return (
        metadata.st_dev, metadata.st_ino, metadata.st_size, metadata.st_mtime_ns,
        metadata.st_ctime_ns, metadata.st_mode,
    )


def source_files(root, excludes):
    pending = [Path(root.path)]
    while pending:
        parent = pending.pop()
        verify_metadata(parent.lstat())
        with os.scandir(parent) as children:
            for child in children:
                name = name_key(child.name)
                path = Path(child.path)
                relative = path.relative_to(root.path).as_posix()
                if protected(name) or any(fnmatchcase(name, rule) for rule in DEFAULT_EXCLUDES):
                    continue
                if any(fnmatchcase(relative, rule) for rule in excludes):
                    continue
                relative_parts(relative)
                metadata = child.stat(follow_symlinks=False)
                verify_metadata(metadata)
                if metadata.st_dev != root.device:
                    raise Blocked("unexpected_mount")
                if stat.S_ISDIR(metadata.st_mode):
                    pending.append(path)
                elif stat.S_ISREG(metadata.st_mode):
                    yield relative, path, metadata
                else:
                    raise Blocked("unsupported_file")


def target_metadata(root, parts):
    path = Path(root.path)
    for index, part in enumerate(parts):
        path /= part
        try:
            metadata = path.lstat()
        except FileNotFoundError:
            return None
        verify_metadata(metadata)
        if metadata.st_dev != root.device:
            raise Blocked("unexpected_mount")
        if index < len(parts) - 1 and not stat.S_ISDIR(metadata.st_mode):
            raise Blocked("target_conflict")
    return path, metadata


def plan_files(source, target, excludes):
    seen = set()
    entries = []
    for relative, path, metadata in source_files(source, excludes):
        key = name_key(relative)
        if key in seen:
            raise Blocked("name_collision")
        seen.add(key)
        digest = fingerprint(path, metadata, check_secrets=True)
        counterpart = target_metadata(target, relative_parts(relative))
        disposition = "add"
        if counterpart is not None:
            target_path, target_stat = counterpart
            same = stat.S_ISREG(target_stat.st_mode) and metadata.st_size == target_stat.st_size
            if same and fingerprint(target_path, target_stat, check_secrets=False) == digest:
                disposition = "unchanged"
            else:
                disposition = "conflict"
        entries.append(Entry(relative, metadata.st_size, digest, disposition))
    verify_root(source)
    verify_root(target)
    return sorted(entries, key=lambda entry: entry.path)


@contextmanager
def open_root(root):
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    verify_root(root)
    # Walk from the filesystem root so no intermediate symlink is followed.
    current = os.open(Path(root.path).anchor, flags)
    try:
        for component in Path(root.path).parts[1:]:
            following = os.open(component, flags, dir_fd=current)
            os.close(current)
            current = following
        metadata = os.fstat(current)
        if (metadata.st_dev, metadata.st_ino) != (root.device, root.inode):
            raise Blocked("changed_root")
        yield current
    finally:
        os.close(current)


@contextmanager
def open_parent(root_fd, root_device, parts, *, create=False):
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    current = os.dup(root_fd)
    try:
        for directory in parts[:-1]:
            try:
                following = os.open(directory, flags, dir_fd=current)
            except FileNotFoundError:
                if not create:
                    raise
                try:
                    os.mkdir(directory, dir_fd=current)
                except FileExistsError:
                    pass
                following = os.open(directory, flags, dir_fd=current)
            os.close(current)
            current = following
            metadata = os.fstat(current)
            verify_metadata(metadata)
            if metadata.st_dev != root_device:
                raise Blocked("unexpected_mount")
        yield current
    finally:
        os.close(current)


def publish_file(staged, root_fd, root_device, parts):
    """Publish an independently verified file. Link fails if its name already exists."""
    with open_parent(root_fd, root_device, parts, create=True) as parent:
        try:
            os.link(staged, parts[-1], dst_dir_fd=parent, follow_symlinks=False)
        except FileExistsError as exc:
            raise Blocked("changed_target") from exc
