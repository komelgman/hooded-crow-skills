"""Local document discovery and output helpers for Task Context commands."""
from __future__ import annotations

import os
from pathlib import Path
import stat
import sys
import tempfile


def configure_stdio() -> None:
    """CLI output is UTF-8 even when Windows redirects it through a legacy code page."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")


def check_new_file(path: Path) -> None:
    if path.exists() or path.is_symlink():
        raise FileExistsError(f"Output already exists: {path}; choose a new --output file")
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


def documents(inputs: list[Path], root: Path | None = None) -> tuple[list[Path], Path]:
    found: set[Path] = set()
    bases = []
    for item in inputs:
        item = input_path(item)
        bases.append(item if item.is_dir() else item.parent)
        if ".git" in item.parts:
            continue
        if item.is_file():
            if item.suffix.lower() in (".md", ".markdown"):
                found.add(item)
            continue
        for folder, dirs, names in os.walk(item, onerror=walk_error, followlinks=False):
            parent = Path(folder)
            dirs[:] = [d for d in dirs if d != ".git" and not is_link(parent / d)]
            for name in names:
                path = parent / name
                if path.suffix.lower() not in (".md", ".markdown"):
                    continue
                if is_link(path):
                    raise ValueError(f"Input symlinks are not followed: {path}")
                if path.is_file():
                    found.add(path)
    if not found:
        raise ValueError("No Markdown documents in the selected --input scope")
    base = root.resolve(strict=True) if root else Path(os.path.commonpath(bases))
    if not base.is_dir() or any(not path.is_relative_to(base) for path in found):
        raise ValueError("--root must be a directory containing every selected document")
    return sorted(found), base


def write_tree(destination: Path, files: list[tuple[Path, bytes]]) -> None:
    """Create a new tree; on failure remove only outputs created by this call."""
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


def write_updated_file(path: Path, data: bytes, expected: bytes) -> None:
    """Replace an explicitly selected file, checking its previously read contents."""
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
