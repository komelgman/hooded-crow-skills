"""Prepare isolated, reusable test environments for each skill."""
from __future__ import annotations

import hashlib
import re
from pathlib import Path
import shutil
import subprocess
import sys
import venv


def requirements(root: Path, name: str):
    directory = root / 'common/skills' if name == 'common' else root / 'skills' / name
    return [path for path in (directory / 'requirements.txt', directory / 'test-requirements.txt') if path.is_file()]


def environment_path(root: Path, cache: Path, name: str):
    digest = hashlib.sha256()
    digest.update((str(Path(sys.executable).resolve()) + sys.version).encode())
    for path in requirements(root, name):
        digest.update(path.name.encode())
        digest.update(path.read_bytes())
    return cache / name / digest.hexdigest()[:20]


def prepared_python(root: Path, cache: Path, name: str):
    directory = environment_path(root, cache, name)
    python = directory / ('Scripts/python.exe' if sys.platform == 'win32' else 'bin/python')
    return python if (directory / '.ready').is_file() and python.is_file() else None


def prepare(root: Path, cache: Path, name: str):
    existing = prepared_python(root, cache, name)
    if existing:
        return existing
    directory = environment_path(root, cache, name)
    if directory.exists():
        shutil.rmtree(directory)
    directory.parent.mkdir(parents=True, exist_ok=True)
    try:
        venv.EnvBuilder(with_pip=True).create(directory)
        python = directory / ('Scripts/python.exe' if sys.platform == 'win32' else 'bin/python')
        files = requirements(root, name)
        if files:
            args = [str(python), '-m', 'pip', 'install']
            for path in files:
                args += ['-r', str(path)]
            subprocess.run(args, check=True)
        (directory / '.ready').write_text('ready\n')
        return python
    except BaseException:
        shutil.rmtree(directory, ignore_errors=True)
        raise


def clean_unused(root: Path, cache: Path, names, *, all_skills=False):
    if not cache.is_dir():
        return 0
    removed = 0
    selected = set(names)
    for skill_dir in cache.iterdir():
        if skill_dir.is_symlink() or not skill_dir.is_dir():
            continue
        if skill_dir.name not in selected and not all_skills:
            continue
        current = environment_path(root, cache, skill_dir.name) if skill_dir.name in selected else None
        for entry in skill_dir.iterdir():
            if (entry == current or entry.is_symlink() or not entry.is_dir()
                    or not re.fullmatch(r'[0-9a-f]{20}', entry.name) or not (entry / '.ready').is_file()):
                continue
            shutil.rmtree(entry)
            removed += 1
        if not any(skill_dir.iterdir()):
            skill_dir.rmdir()
    return removed
