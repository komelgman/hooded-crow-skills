"""Repository-only skill validation; installed skills do not import this module."""
from __future__ import annotations

import ast
import fnmatch
import json
import os
from pathlib import Path
import re
import shutil
import site
import subprocess
import sys
import tempfile

from common.skills.processes import run_process

ROOT = Path(__file__).resolve().parents[2]
WORKER = Path(__file__).with_name('test_worker.py')
NETWORK_GUARD = '''import socket, ipaddress
_original_connect = socket.socket.connect
_original_connect_ex = socket.socket.connect_ex
_original_getaddrinfo = socket.getaddrinfo
def _local(address):
    if not isinstance(address, tuple): return
    host = address[0]
    if host == 'localhost': return
    try:
        if ipaddress.ip_address(host).is_loopback: return
    except ValueError: pass
    raise RuntimeError('EXTERNAL_ACCESS_BLOCKED: only loopback connections are permitted in skill tests')
def _connect(self, address):
    _local(address)
    return _original_connect(self, address)
def _connect_ex(self, address):
    _local(address)
    return _original_connect_ex(self, address)
def _getaddrinfo(host, port, *args, **kwargs):
    if host is not None: _local((host, port))
    return _original_getaddrinfo(host, port, *args, **kwargs)
socket.socket.connect = _connect
socket.socket.connect_ex = _connect_ex
socket.getaddrinfo = _getaddrinfo
'''


def clean_environment(home: Path, inherited=None, *, isolated=False):
    """Use dedicated writable state and omit inherited credentials/configuration."""
    inherited = os.environ if inherited is None else inherited
    keys = ('PATH', 'SYSTEMROOT', 'SystemRoot', 'WINDIR', 'PATHEXT', 'LANG', 'LC_ALL')
    env = {key: inherited[key] for key in keys if key in inherited}
    home = Path(home).resolve()
    home.mkdir(parents=True, exist_ok=True)
    temporary = home/'tmp'; temporary.mkdir(exist_ok=True)
    guard = home/'python-guard'; guard.mkdir(exist_ok=True)
    (guard/'sitecustomize.py').write_text(NETWORK_GUARD, encoding='utf-8')
    # Keep installed third-party libraries accessible after replacing HOME, not arbitrary inherited PYTHONPATH.
    dependencies = [] if isolated else list(dict.fromkeys(path for path in [*site.getsitepackages(), site.getusersitepackages(),
        *(p for p in sys.path if Path(p).name in ('site-packages','dist-packages'))] if Path(path).is_dir()))
    env.update(HOME=str(home), USERPROFILE=str(home), XDG_CONFIG_HOME=str(home/'config'),
               XDG_STATE_HOME=str(home/'state'), XDG_CACHE_HOME=str(home/'cache'),
               AGENTS_HOME=str(home/'agents'), TMPDIR=str(temporary), TEMP=str(temporary), TMP=str(temporary),
               PYTHONPATH=os.pathsep.join([str(guard), *dependencies]), PYTHONNOUSERSITE='1', PYTHONDONTWRITEBYTECODE='1',
               PYTHONUTF8='1')
    return env


def execute_suite(start: Path, report_dir: Path, *, allowed_skips=(), environment=None, timeout=240, python=None):
    """A zero exit is insufficient: require a nonempty reported collection and known skips."""
    if environment is None:
        with tempfile.TemporaryDirectory(prefix='skill-test-home-') as temporary:
            return execute_suite(start,report_dir,allowed_skips=allowed_skips,
                environment=clean_environment(Path(temporary)/'home', isolated=python is not None),timeout=timeout,python=python)
    report_dir = Path(report_dir).resolve(); report_dir.mkdir(parents=True, exist_ok=True)
    report_path, log_path = report_dir/'worker.json', report_dir/'tests.log'
    report_path.unlink(missing_ok=True)
    env = environment if environment is not None else clean_environment(report_dir/'home')
    if python is not None:
        env = dict(env, PATH=str(Path(python).parent) + os.pathsep + env.get('PATH', ''))
    with log_path.open('w', encoding='utf-8') as log:
        try:
            process = run_process([str(python or sys.executable), str(WORKER), '--start', str(Path(start).resolve()),
                                      '--report', str(report_path)], cwd=Path(start).resolve().parent,
                                     env=env, stdout=log, stderr=subprocess.STDOUT, timeout=timeout)
        except subprocess.TimeoutExpired:
            return {'status':'TIMEOUT', 'executed':0, 'failed':0, 'skipped':[], 'log_path':str(log_path)}
    try:
        summary = json.loads(report_path.read_text())
        if not isinstance(summary, dict) or not all(key in summary for key in (
                'tests_run', 'collected', 'failed', 'skipped', 'unexpected_successes')):
            raise ValueError('Invalid worker summary')
    except (OSError, ValueError):
        return {'status':'NO_SUMMARY', 'executed':0, 'failed':0, 'skipped':[], 'log_path':str(log_path)}
    unknown = [skip for skip in summary['skipped'] if not any(
        fnmatch.fnmatchcase(skip['id'], entry['pattern']) for entry in allowed_skips)]
    executed = summary['tests_run'] - len(summary['skipped'])
    if summary['failed'] or summary['unexpected_successes'] or process.returncode:
        status = 'FAILED'
    elif unknown:
        status = 'UNEXPECTED_SKIP'
    elif executed == 0:
        status = 'NO_TESTS'
    elif summary['collected'] != summary['tests_run']:
        status = 'INCOMPLETE'
    else:
        status = 'PASSED'
    return dict(summary, status=status, executed=executed, log_path=str(log_path))


def skill_metadata(directory: Path):
    lines = (directory/'SKILL.md').read_text(encoding='utf-8').splitlines()
    if not lines or lines[0] != '---' or '---' not in lines[1:]:
        raise ValueError(f'{directory.name}: missing YAML frontmatter')
    header = lines[1:lines[1:].index('---')+1]
    values = {}
    for index, line in enumerate(header):
        match = re.fullmatch(r'(name|description):\s*(.*)', line)
        if not match: continue
        key, value = match.groups()
        if key in values: raise ValueError(f'{directory.name}: duplicate {key}')
        if value in ('>', '|', '>-', '|-'):
            chunks=[]
            for following in header[index+1:]:
                if following and not following.startswith((' ', '\t')): break
                chunks.append(following.strip())
            value = ('\n' if value.startswith('|') else ' ').join(chunks).strip()
        elif value.startswith(('"', "'")):
            try: value = ast.literal_eval(value)
            except (ValueError, SyntaxError): raise ValueError(f'{directory.name}: invalid quoted {key}') from None
        values[key] = value
    name, description = values.get('name'), values.get('description')
    if not isinstance(name, str) or not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', name) or len(name)>64 or name != directory.name:
        raise ValueError(f'{directory.name}: invalid or mismatching skill name')
    if not isinstance(description, str) or not description.strip() or len(description)>200:
        raise ValueError(f'{directory.name}: description must contain 1..200 characters')
    return values


def entrypoints(skill_dir: Path):
    """Every executable entry must be declared public or explicitly internal."""
    found = set()
    for path in (skill_dir/'scripts').rglob('*'):
        if not path.is_file() or '__pycache__' in path.parts: continue
        if path.suffix == '.py':
            tree = ast.parse(path.read_text(encoding='utf-8'))
            executable = (path.read_bytes().startswith(b'#!') and os.access(path,os.X_OK)) or any(
                (isinstance(node, ast.If) and '__main__' in ast.unparse(node.test))
                or (isinstance(node,ast.Expr) and isinstance(node.value,ast.Call)
                    and isinstance(node.value.func,ast.Name) and node.value.func.id=='main')
                for node in tree.body)
        else:
            executable = path.suffix == '.sh' or (not path.suffix and path.read_bytes().startswith(b'#!'))
        if executable: found.add(path.relative_to(skill_dir).as_posix())
    return found


def load_registry(root: Path = ROOT):
    path = root/'common/skills/registry.json'
    registry = json.loads(path.read_text(encoding='utf-8'))
    if registry.get('schema_version') != 1 or not isinstance(registry.get('skills'), dict) or not registry['skills']:
        raise ValueError('Invalid or empty skill registry')
    skills = registry['skills']
    found = {p.name for p in (root/'skills').iterdir() if p.is_dir() and (p/'SKILL.md').is_file()}
    if found != set(skills):
        raise ValueError(f'Skill registry mismatch: unregistered={sorted(found-set(skills))}, missing={sorted(set(skills)-found)}')
    for name, spec in skills.items():
        directory = root/'skills'/name
        skill_metadata(directory)
        if spec.get('tests') != 'tests' or not list((directory/'tests').glob('test_*.py')):
            raise ValueError(f'{name}: missing or empty test suite')
        declared = [command['path'] for command in spec['commands']] + spec['internal_entrypoints']
        if len(declared) != len(set(declared)) or entrypoints(directory) != set(declared):
            raise ValueError(f'{name}: command registry mismatch: discovered={sorted(entrypoints(directory)-set(declared))}, missing={sorted(set(declared)-entrypoints(directory))}')
        kind = spec.get('kind', 'command')
        if kind not in ('command', 'instruction-only'):
            raise ValueError(f'{name}: invalid skill kind')
        if kind == 'command' and not spec.get('commands'):
            raise ValueError(f'{name}: no public commands')
        if kind == 'instruction-only' and declared:
            raise ValueError(f'{name}: instruction-only skill cannot declare entrypoints')
        for skip in spec.get('optional_skips', []):
            if not skip.get('pattern') or not skip.get('reason'): raise ValueError(f'{name}: invalid optional skip')
    return skills


def command_argv(command, python=None):
    python = str(python or sys.executable)
    if command.get('module'):
        return [python, '-m', command['module']]
    return [python if command['path'].endswith('.py') else 'bash', command['path']]


def check_installed_copy(source: Path, spec: dict, output: Path, *, python=None):
    """Compile no code into the installed package; start its real declared entrypoints."""
    from common.skills.validate_contract import validate_describe
    output.mkdir(parents=True, exist_ok=True)
    installed = output/source.name
    shutil.copytree(source, installed, ignore=shutil.ignore_patterns('tests','__pycache__','*.pyc','.git','config.json'))
    skill_metadata(installed)
    env = clean_environment(output/'home', isolated=python is not None)
    if python is not None:
        env['PATH'] = str(Path(python).parent) + os.pathsep + env.get('PATH', '')
    env.update(SERVICE_API_KEY='synthetic-validation-secret', API_TOKEN='synthetic-validation-secret',
               SERVICE_PASSWORD='synthetic-validation-secret')
    errors = []
    with (output/'cli.log').open('w', encoding='utf-8') as log:
        for command in spec['commands']:
            argv = command_argv(command, python)
            flags = ['--describe'] if command['describe'] != 'none' else ['--help']
            try:
                proc = run_process([*argv, *flags], cwd=installed, env=env, capture_output=True, text=True, timeout=20)
                log.write(command['path']+' '+str(flags)+'\n'+proc.stdout+proc.stderr+'\n')
                if proc.returncode:
                    errors.append(f"{command['path']}: description/help exited {proc.returncode}")
                elif command['describe'] != 'none':
                    value=json.loads(proc.stdout)
                    if command['describe']=='shared': errors.extend(f"{command['path']}: {error}" for error in validate_describe(value))
                    elif not isinstance(value,dict) or not value.get('name') or not isinstance(value.get('arguments'),list) or not isinstance(value.get('exit_codes'),dict):
                        errors.append(f"{command['path']}: invalid scanner description")
                invalid = run_process([*argv,'--unknown-option'], cwd=installed, env=env, capture_output=True, text=True, timeout=20)
                log.write(command['path']+' invalid arguments\n'+invalid.stdout+invalid.stderr+'\n')
                if invalid.returncode==0: errors.append(f"{command['path']}: accepted unknown arguments")
                if command.get('error_guard') and command['error_guard'] not in invalid.stdout+invalid.stderr:
                    errors.append(f"{command['path']}: missing failure marker {command['error_guard']}")
                if 'synthetic-validation-secret' in proc.stdout+proc.stderr+invalid.stdout+invalid.stderr:
                    errors.append(f"{command['path']}: leaked synthetic credential")
                if 'output_probe' in command:
                    for output_args in ([], ['--output-dir', 'relative']):
                        probe = run_process([*argv, *command['output_probe'], *output_args], cwd=installed,
                                            env=env, capture_output=True, text=True, timeout=20)
                        text = probe.stdout + probe.stderr
                        log.write(command['path']+' output probe\n'+text+'\n')
                        if probe.returncode == 0 or 'output-dir' not in text or 'Traceback' in text or 'EXTERNAL_ACCESS_BLOCKED' in text:
                            errors.append(f"{command['path']}: invalid output path not rejected before external setup")
            except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
                errors.append(f"{command['path']}: {type(exc).__name__}")
    return {'status':'FAILED' if errors else 'PASSED', 'errors':errors, 'commands':len(spec['commands']), 'log_path':str(output/'cli.log')}


def _package_files(root: Path):
    return {file.relative_to(root).as_posix() for file in root.rglob('*') if file.is_file()
            and not any(part in ('tests','__pycache__','.git') for part in file.relative_to(root).parts)
            and file.name!='config.json' and file.suffix!='.pyc'}


def check_installed_catalog(source_root: Path, installed_root: Path, selected: dict):
    """Inspect only this repository's skills in a discovery directory; never install or delete."""
    rows=[]
    for name in selected:
        source=Path(source_root)/'skills'/name
        installed=Path(installed_root)/name
        if not installed.is_dir():
            rows.append({'skill':name,'status':'MISSING','changed':[]})
            continue
        expected,actual=_package_files(source),_package_files(installed)
        changed=set(expected^actual)
        for relative in expected&actual:
            if (installed/relative).read_bytes()!=(source/relative).read_bytes():changed.add(relative)
        rows.append({'skill':name,'status':'STALE' if changed else 'PASSED','changed':sorted(changed)})
    return {'status':'PASSED' if rows and all(row['status']=='PASSED' for row in rows) else 'FAILED','skills':rows}
