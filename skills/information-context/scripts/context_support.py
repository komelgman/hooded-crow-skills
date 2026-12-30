"""Local document discovery and output helpers for Task Context commands."""
from __future__ import annotations

from contextlib import contextmanager, ExitStack
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import stat
import sys
import tempfile
import unicodedata

from file_lock import file_lock


def configure_stdio() -> None:
    """CLI output is UTF-8 even when Windows redirects it through a legacy code page."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")


def check_new_file(path: Path) -> None:
    if path.exists() or path.is_symlink():
        raise FileExistsError(f"Output already exists: {path}; choose a new --output file")
    input_path(path.parent)
    if not path.parent.is_dir():
        raise FileNotFoundError(f"Output parent must be an existing directory: {path.parent}")


def write_new_file(path: Path, content: bytes) -> None:
    """Publish a complete file without replacing any existing destination."""
    check_new_file(path)
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".task-context-", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        # A hard link publishes all bytes at once and fails if the destination appeared.
        os.link(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def is_link(path: Path) -> bool:
    if path.is_symlink():
        return True
    return os.name == "nt" and getattr(path.lstat(), "st_reparse_tag", None) == stat.IO_REPARSE_TAG_MOUNT_POINT


def input_path(path: Path) -> Path:
    """Resolve a selected path without entering linked directories."""
    absolute = path.absolute()
    for candidate in (absolute, *absolute.parents):
        if not is_link(candidate):
            continue
        if (candidate != absolute and sys.platform == "darwin"
                and candidate in (Path("/tmp"), Path("/var"), Path("/etc"))
                and candidate.resolve() == Path("/private") / candidate.name):
            continue
        raise ValueError(f"Input symlinks are not followed: {candidate}")
    return path.resolve(strict=True)


def walk_error(error: OSError) -> None:
    raise error


def absolute(path: Path) -> Path:
    """Compare local addresses lexically, without dereferencing their targets."""
    value = Path(os.path.abspath(path))
    if sys.platform == "darwin" and len(value.parts) > 1 and value.parts[1] in ("tmp", "var", "etc"):
        alias = Path(value.anchor) / value.parts[1]
        if alias.resolve() == Path("/private") / alias.name:
            return Path("/private").joinpath(*value.parts[1:])
    return value


def under(path: Path, roots) -> bool:
    if sys.platform == "darwin" and roots:
        # View exclusions stay conservative on common case-insensitive macOS volumes.
        def folded(value):
            return Path(unicodedata.normalize("NFC", str(value)).casefold())
        return any(folded(path).is_relative_to(folded(base)) for base in roots)
    return any(path.is_relative_to(base) for base in roots)


def covered_link(alias, selected):
    """Compare the link value, without traversing it, to separately selected roots."""
    try:
        value = os.readlink(alias)
    except OSError:
        return False
    if os.name == "nt":
        value = value.removeprefix("\\\\?\\")
    return absolute(alias.parent / value) in selected


@dataclass(frozen=True)
class Scope:
    paths: list[Path]
    base: Path
    inputs: tuple[Path, ...]
    views: tuple[Path, ...]
    skipped_links: int

    def coverage_errors(self):
        if self.skipped_links:
            return [f"Skipped {self.skipped_links} linked directories. Select authorized physical roots explicitly."]
        return []


def select_scope(inputs: list[Path], root: Path | None = None, views=(), *, allow_empty=False) -> Scope:
    """Constrain inputs before walking. Never infer permission from a link or metadata."""
    boundary = input_path(root) if root else None
    if boundary and not boundary.is_dir():
        raise ValueError("--root must be a directory containing every selected document")
    excluded = tuple(absolute(p) for p in (views or ()))
    selected = []
    for arg in inputs:
        path = absolute(arg)
        if boundary and not path.is_relative_to(boundary):
            raise ValueError("Selected input outside --root")
        if under(path, excluded):
            raise ValueError("Selected input is in a derived view")
        item = input_path(arg)
        if item != path or (boundary and not item.is_relative_to(boundary)):
            raise ValueError("Input resolved outside its selected location")
        if ".git" in item.parts:
            raise ValueError("Git internals are not a document source")
        if not (item.is_file() or item.is_dir()):
            raise ValueError("Expected a regular file or a directory")
        selected.append(item)
    physical = {p for p in selected if p.is_dir()}
    found: set[Path] = set()
    skipped = set()
    bases = []
    for item in selected:
        bases.append(item if item.is_dir() else item.parent)
        if item.is_file():
            if item.suffix.lower() in (".md", ".markdown"):
                found.add(item)
            continue
        for folder, dirs, names in os.walk(item, onerror=walk_error, followlinks=False):
            parent = Path(folder)
            for name in dirs[:]:
                path = parent / name
                if name == ".git" or under(path, excluded):
                    dirs.remove(name)
                elif is_link(path):
                    if not covered_link(path, physical):
                        skipped.add(path)
                    dirs.remove(name)
            for name in names:
                path = parent / name
                if under(path, excluded) or path.suffix.lower() not in (".md", ".markdown"):
                    continue
                if is_link(path):
                    raise ValueError(f"Input symlinks are not followed: {path}")
                if path.is_file():
                    found.add(path)
    if not found and not allow_empty:
        detail = " (linked directories skipped)" if skipped else ""
        raise ValueError("No Markdown documents in the selected --input scope" + detail)
    base = boundary or Path(os.path.commonpath(bases))
    return Scope(sorted(found), base, tuple(sorted(set(selected))), excluded, len(skipped))


def documents(inputs: list[Path], root: Path | None = None, views=()) -> tuple[list[Path], Path]:
    scope = select_scope(inputs, root, views)
    if scope.skipped_links:
        raise ValueError(scope.coverage_errors()[0])
    return scope.paths, scope.base


def write_tree(destination: Path, files: list[tuple[Path, bytes]]) -> None:
    """Create a new tree; on failure remove only outputs created by this call."""
    input_path(destination.parent)
    destination.mkdir()
    created_files, created_dirs = [], [destination]
    try:
        for relative, data in files:
            if relative.is_absolute() or ".." in relative.parts:
                raise ValueError("Output paths must stay inside the destination")
            target = destination / relative
            pending = []
            parent = target.parent
            while parent != destination and not parent.exists():
                pending.append(parent)
                parent = parent.parent
            for parent in reversed(pending):
                parent.mkdir()
                created_dirs.append(parent)
            write_new_file(target, data)
            created_files.append(target)
    except BaseException:
        for path in reversed(created_files):
            path.unlink(missing_ok=True)
        for path in reversed(created_dirs):
            try:
                path.rmdir()
            except OSError:
                pass
        raise


@contextmanager
def locked_paths(paths):
    """Use stable, ordered side locks. Locking a replaced inode would not protect its new owner."""
    directory = Path(tempfile.gettempdir()).resolve() / ("ic-locks-" + str(getattr(os, "getuid", lambda: "local")()))
    directory.mkdir(mode=0o700, exist_ok=True)
    input_path(directory)
    if os.name != "nt" and (directory.stat().st_uid != os.getuid() or directory.stat().st_mode & 0o077):
        raise ValueError("Expected a private lock directory")
    keys = set()
    for path in paths:
        name = unicodedata.normalize("NFC", str(absolute(path))).casefold()
        keys.add(hashlib.sha256(os.fsencode(name)).hexdigest())
    with ExitStack() as stack:
        for key in sorted(keys):
            filename = directory / (key + ".lock")
            if filename.is_symlink():
                raise ValueError("Unexpected link for a coordination file")
            stream = stack.enter_context(filename.open("a+b"))
            try:
                stack.enter_context(file_lock(stream, blocking=False))
            except BlockingIOError as exc:
                raise ValueError("Concurrent writer active; keep the proposed change and reread the inputs") from exc
        yield


def write_updated_file(path: Path, data: bytes, expected: bytes) -> None:
    """Compare and replace under the same lock used by every cooperating writer."""
    with locked_paths([path]):
        replace_locked(path, data, expected)


def replace_locked(path: Path, data: bytes, expected: bytes) -> None:
    """Caller holds the lock for this path across the whole operation."""
    path = input_path(path)
    mode = stat.S_IMODE(path.stat().st_mode)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".task-context-", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        temporary.chmod(mode)
        if input_path(path).read_bytes() != expected:
            raise ValueError("Input changed during preparation; reread it before updating")
        os.replace(temporary, path)
        if input_path(path).read_bytes() != data:
            raise ValueError("File changed after replacement; review the current original before continuing")
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def result_envelope(options: dict, *, operation: str, result=None, error=None, size=0,
                    errors=None, warnings=None, count=0, recovery=None) -> dict:
    problems = list(errors or [])
    if error is not None:
        problems.append(str(error))
    status = "success"
    if problems:
        status = "partial" if result else "error"
    envelope = {
        "schema_version": "1.0", "operation": operation, "status": status, "complete": not problems,
        "requested_options": options, "effective_options": dict(options),
        "artifact_dir": None, "manifest_path": None,
        "artifact_summary": {"count": count, "bytes": size, "index_path": None},
        "result": result or {}, "warnings": list(warnings or []), "errors": problems,
    }
    if problems:
        envelope["next_action"] = {
            "type": "stop", "allowed": False,
            "reason": recovery or "Correct the reported input or path before retrying.",
        }
    return envelope
