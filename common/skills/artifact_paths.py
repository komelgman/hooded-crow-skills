"""Manage local artifacts and persistent storage for independent skills."""
import argparse
from contextlib import ExitStack, contextmanager
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import time

if __package__:
    from .file_lock import file_lock
else:
    from file_lock import file_lock

OUTPUT_HELP = 'Required absolute --output-dir; see references/artifact-storage.md'
RUN_MARKER = '.agents-run.json'
RETENTION_SECONDS = 7 * 86400
MAX_RUN_BYTES = 1024 ** 3


def configure_stdio():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8')


def absolute_path(value):
    if not value or not Path(value).is_absolute():
        raise ValueError(OUTPUT_HELP)
    return Path(value).resolve()


def _is_link(path):
    try:
        metadata = path.lstat()
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(metadata.st_mode) or (
        os.name == 'nt' and getattr(metadata, 'st_reparse_tag', None) == stat.IO_REPARSE_TAG_MOUNT_POINT)


def _no_symlinks(path):
    for item in (path, *path.parents):
        if sys.platform == 'darwin' and str(item) in ('/var', '/tmp', '/etc'):
            continue  # macOS system aliases; all application-controlled symlinks remain forbidden.
        if _is_link(item):
            raise ValueError(f'Working directory must not pass through symlinks: {item}')


def _git(path, *args):
    try:
        return subprocess.run(['git', '-C', str(path), *args], capture_output=True, text=True, encoding='utf-8', timeout=10)
    except FileNotFoundError:
        raise ValueError('Git is required to verify working directory exclusions') from None


def _protect_git_destination(path):
    ancestor = path
    while not ancestor.exists() and ancestor != ancestor.parent:
        ancestor = ancestor.parent
    repository = _git(ancestor, 'rev-parse', '--show-toplevel')
    if repository.returncode:
        if 'not a git repository' in repository.stderr:
            return
        raise ValueError('Cannot determine Git repository for working directory')
    root = Path(repository.stdout.strip()).resolve()
    relative = path.relative_to(root).as_posix()
    if relative == '.':
        raise ValueError('Working directory cannot be the Git repository root')
    tracked = _git(root, '--literal-pathspecs', 'ls-files', '--', relative)
    if tracked.returncode or tracked.stdout:
        raise ValueError('Working directory contains tracked Git files')
    ignored = _git(root, 'check-ignore', '-q', '--', relative + '/')
    if ignored.returncode == 0:
        return
    if ignored.returncode != 1:
        raise ValueError('Cannot verify Git ignore rules')
    location = _git(root, 'rev-parse', '--git-path', 'info/exclude')
    if location.returncode:
        raise ValueError('Cannot locate local Git exclude file')
    exclude = Path(location.stdout.strip())
    if not exclude.is_absolute():
        exclude = root / exclude
    # Git ignore patterns have their own escaping; quote metacharacters literally.
    pattern = relative.replace('\\', '\\\\')
    for char in '*?[] ':
        pattern = pattern.replace(char, '\\' + char)
    try:
        with exclude.open('a', encoding='utf-8') as stream:
            stream.write('\n/' + pattern + '/\n')
    except OSError as exc:
        raise ValueError(f'Cannot set local Git exclusion: {exc.strerror}') from None
    if _git(root, 'check-ignore', '-q', '--', relative + '/').returncode:
        raise ValueError('Git does not ignore the selected working directory')


def prepare_output_dir(value):
    """Validate explicit output and Git safety before any external requests."""
    if not value or not Path(value).is_absolute():
        raise ValueError(OUTPUT_HELP)
    raw = Path(value)
    _no_symlinks(raw)
    path = raw.resolve()
    _protect_git_destination(path)
    try:
        path.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryFile(dir=path):
            pass
    except OSError as exc:
        raise ValueError(f'Cannot write --output-dir {path}: {exc.strerror}; see references/artifact-storage.md') from None
    return path


def resolve_work_base(project_root=None, *, create=True):
    if project_root is None:
        raise ValueError('Required absolute --project-root from agent workspace context; cwd is not used')
    project = absolute_path(project_root)
    if not project.is_dir():
        raise ValueError(f'Project directory does not exist: {project}')
    repository = _git(project, 'rev-parse', '--show-toplevel')
    if repository.returncode == 0:
        project = Path(repository.stdout.strip()).resolve()
    elif 'not a git repository' not in repository.stderr:
        raise ValueError('Cannot determine project Git root')
    override = os.environ.get('AGENTS_HOME')
    if override:
        if not Path(override).is_absolute():
            raise ValueError('AGENTS_HOME must be absolute')
        _no_symlinks(Path(override))
        identity = hashlib.sha256(str(project).encode()).hexdigest()[:16]
        base, source = Path(override) / 'projects' / identity, 'environment'
    else:
        base, source = project / '.agents-home', 'project'
    if create:
        return prepare_output_dir(base), source
    _no_symlinks(base)
    return base, source


def _safe_parts(value):
    parts = value.split('/')
    if any(not part or part in ('.', '..') or '\\' in part or ':' in part for part in parts):
        raise ValueError('skill and scope must be safe relative path components')
    return parts


def _tree_bytes(directory):
    _no_symlinks(directory)
    total = 0
    for item in directory.rglob('*'):
        if _is_link(item):
            raise ValueError(f'Symlink in managed run: {item}')
        if item.is_file():
            total += item.stat().st_size
    return total


@contextmanager
def _runs_lock(runs):
    """OS lock serializes cleanup, reopening and completion across processes."""
    runs = prepare_output_dir(runs)
    with (runs / '.maintenance.lock').open('a+b') as stream, ExitStack() as stack:
        try:
            stack.enter_context(file_lock(stream, blocking=False))
        except OSError:
            raise ValueError('Working directory maintenance is busy; no files were deleted') from None
        yield


def _run_budget(max_bytes):
    if max_bytes is None:
        raw = os.environ.get('AGENTS_HOME_RUNS_MAX_BYTES')
        if raw is None:
            return MAX_RUN_BYTES
        if not raw.isascii() or not raw.isdecimal():
            raise ValueError('AGENTS_HOME_RUNS_MAX_BYTES must be a nonnegative integer in bytes; 0 disables the size limit')
        max_bytes = int(raw)
    if type(max_bytes) is not int or max_bytes < 0:
        raise ValueError('Run budget must be a nonnegative integer in bytes')
    return max_bytes


def cleanup_runs(runs, *, now=None, max_bytes=None):
    runs = Path(runs)
    if not runs.exists():
        return
    with _runs_lock(runs):
        _cleanup_runs(runs, now=now, max_bytes=max_bytes)


def _cleanup_runs(runs, *, now=None, max_bytes=None):
    """Prune only explicitly completed managed runs; preserve unknown/active data."""
    max_bytes = _run_budget(max_bytes)
    runs = Path(runs)
    if not runs.exists():
        return
    now = time.time() if now is None else now
    total = _tree_bytes(runs)
    candidates = []
    for marker in runs.glob('*/' + RUN_MARKER):
        try:
            data = json.loads(marker.read_text(encoding='utf-8'))
            if not isinstance(data, dict):
                continue
            completed = data.get('completed_at')
            if (data.get('schema') == 'agents-home/1' and type(completed) in (int, float)
                    and math.isfinite(completed)):
                candidates.append((completed, marker.parent))
        except (OSError, ValueError):
            continue
    for completed, run in sorted(candidates):
        if now - completed <= RETENTION_SECONDS and (max_bytes == 0 or total <= max_bytes):
            continue
        size = _tree_bytes(run)
        shutil.rmtree(run)
        total -= size
    if max_bytes and total > max_bytes:
        raise ValueError(f'Working directory exceeds run budget ({max_bytes} bytes); active or unknown files were preserved. Set AGENTS_HOME_RUNS_MAX_BYTES for a larger budget')


def _write_marker(run, completed):
    temporary = run / (RUN_MARKER + '.tmp-' + str(os.getpid()))
    temporary.write_text(json.dumps({'schema': 'agents-home/1', 'completed_at': completed}), encoding='utf-8')
    temporary.replace(run / RUN_MARKER)


def resolve_artifact_dir(skill, scope, project_root=None):
    skill_parts, scope_parts = _safe_parts(skill), _safe_parts(scope)
    if len(skill_parts) != 1:
        raise ValueError('skill must be one path component')
    base, source = resolve_work_base(project_root)
    runs = base / skill / 'runs'
    # Hierarchical scope names remain supported, encoded into one unambiguous component.
    scope_id = scope if len(scope_parts) == 1 else hashlib.sha256(scope.encode()).hexdigest()
    run = runs / scope_id
    with _runs_lock(runs):
        _cleanup_runs(runs)
        output = prepare_output_dir(run / 'result')
        _write_marker(run, None)
    return {'base_dir': str(base), 'output_dir': str(output), 'source': source}


def resolve_persistent_dir(skill, scope, project_root=None):
    skill_parts, scope_parts = _safe_parts(skill), _safe_parts(scope)
    if len(skill_parts) != 1:
        raise ValueError('skill must be one path component')
    base, source = resolve_work_base(project_root)
    directory = prepare_output_dir(base / skill / 'persistent' / Path(*scope_parts))
    return {'base_dir': str(base), 'persistent_dir': str(directory), 'source': source}


def inspect_persistent(skill, project_root=None, scope=None):
    skill_parts = _safe_parts(skill)
    if len(skill_parts) != 1:
        raise ValueError('skill must be one path component')
    scope_parts = _safe_parts(scope) if scope else []
    base, source = resolve_work_base(project_root, create=False)
    target = base / skill / 'persistent' / Path(*scope_parts)
    _no_symlinks(target)
    if target.exists() and not target.is_dir():
        raise ValueError('Persistent inspection target must be a directory')
    entries, errors = [], []
    for entry in sorted(target.iterdir()) if target.exists() else []:
        total, files, symlinks, latest = 0, 0, 0, None
        pending = [entry]
        while pending:
            item = pending.pop()
            try:
                stat = item.lstat()
                latest = max(latest or stat.st_mtime, stat.st_mtime)
                if _is_link(item):
                    symlinks += 1
                elif item.is_dir():
                    pending.extend(item.iterdir())
                elif item.is_file():
                    total += stat.st_size
                    files += 1
            except OSError as exc:
                errors.append({'path': str(item.relative_to(target)), 'error': exc.strerror or type(exc).__name__})
        entries.append({'name': entry.name, 'bytes': total, 'files': files, 'symlinks': symlinks,
                        'modified_at': datetime.fromtimestamp(latest, timezone.utc).isoformat() if latest is not None else None})
    return {'status': 'partial' if errors else 'success', 'base_dir': str(base),
            'persistent_dir': str(target), 'source': source, 'entries': entries, 'errors': errors}


def finish_run(run, *, now=None):
    """Record a terminated managed operation; callers must serialize access to runs."""
    run = Path(run)
    _no_symlinks(run)
    if run.parent.name != 'runs' or not run.is_dir():
        raise ValueError('Expected existing managed run under runs/')
    with _runs_lock(run.parent):
        _write_marker(run, time.time() if now is None else now)


def finish_artifact_dir(output_dir, *, now=None):
    output = absolute_path(output_dir)
    _no_symlinks(Path(output_dir))
    run = output.parent
    marker = run / RUN_MARKER
    if output.name != 'result' or run.parent.name != 'runs' or not marker.is_file():
        raise ValueError('Only resolver-managed results can be marked complete')
    data = json.loads(marker.read_text(encoding='utf-8'))
    if not isinstance(data, dict) or data.get('schema') != 'agents-home/1':
        raise ValueError('Unknown run marker')
    finish_run(run, now=now)


@contextmanager
def temporary_work_dir(output_dir):
    """Intermediate files stay under selected output and are removed on normal/error exit."""
    output = prepare_output_dir(output_dir)
    managed = False
    if output.name == 'result' and output.parent.parent.name == 'runs':
        try:
            marker = json.loads((output.parent / RUN_MARKER).read_text(encoding='utf-8'))
            managed = isinstance(marker, dict) and marker.get('schema') == 'agents-home/1'
        except (OSError, ValueError):
            pass
    parent = output.parent / 'tmp' if managed else output / 'tmp'
    parent = prepare_output_dir(parent)
    with tempfile.TemporaryDirectory(prefix='work-', dir=parent) as directory:
        yield Path(directory)


def main():
    configure_stdio()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--skill')
    parser.add_argument('--scope')
    parser.add_argument('--project-root', help='Absolute project path from agent context; never cwd')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--finish', metavar='OUTPUT_DIR', help='Mark managed operation complete after terminal exit')
    mode.add_argument('--persistent', action='store_true', help='Select persistent storage without automatic cleanup')
    mode.add_argument('--inspect-persistent', action='store_true', help='Inspect persistent storage metadata')
    args = parser.parse_args()
    try:
        if args.finish:
            finish_artifact_dir(args.finish)
            print(json.dumps({'completed': True, 'output_dir': args.finish}))
        elif args.inspect_persistent:
            if not args.skill:
                parser.error('--skill is required')
            result = inspect_persistent(args.skill, args.project_root, args.scope)
            print(json.dumps(result))
            return int(result['status'] != 'success')
        else:
            if not args.skill or not args.scope:
                parser.error('--skill and --scope are required')
            result = (resolve_persistent_dir(args.skill, args.scope, args.project_root) if args.persistent else
                      resolve_artifact_dir(args.skill, args.scope, args.project_root))
            print(json.dumps(result))
    except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
        parser.error(str(exc))


if __name__ == '__main__': raise SystemExit(main())
