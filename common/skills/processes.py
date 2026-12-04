"""Run trusted validation subprocesses with bounded lifetimes for their owned children."""
from __future__ import annotations

import os
from pathlib import Path
import signal
import subprocess


def _descendants(parent):
    pairs=[]
    if Path('/proc').is_dir():
        for path in Path('/proc').glob('[0-9]*/stat'):
            try:
                raw=path.read_text();tail=raw[raw.rindex(')')+2:].split()
                pairs.append((int(path.parent.name),int(tail[1])))
            except (OSError,ValueError,IndexError):pass
    else:
        result=subprocess.run(['ps','-axo','pid=,ppid='],capture_output=True,text=True,timeout=3)
        if result.returncode or not result.stdout.strip():
            raise PermissionError('Cannot inspect process ancestry')
        for line in result.stdout.splitlines():
            try:pairs.append(tuple(map(int,line.split())))
            except ValueError:pass
    owned={parent}
    while True:
        additional={pid for pid,ppid in pairs if ppid in owned}-owned
        if not additional:break
        owned.update(additional)
    return owned-{parent}


def _kill_tree(process):
    if os.name=='nt':
        subprocess.run(['taskkill','/PID',str(process.pid),'/T','/F'],capture_output=True,timeout=10)
        if process.poll() is None:process.kill()
        return
    # The child owns a new session. Freeze it while collecting descendants;
    # separate sessions created by its own fixtures are still descendants.
    try:os.killpg(process.pid,signal.SIGSTOP)
    except ProcessLookupError:pass
    try:
        descendants=_descendants(process.pid)
    except (OSError,subprocess.TimeoutExpired):
        descendants=set()
    for pid in descendants:
        try:os.kill(pid,signal.SIGKILL)
        except ProcessLookupError:pass
    try:os.killpg(process.pid,signal.SIGKILL)
    except ProcessLookupError:pass


def run_process(argv, *, timeout, cwd=None, env=None, capture_output=False, text=False,
                stdout=None, stderr=None, input=None):
    # Refuse before starting a fixture when its descendants could not be inspected.
    if os.name!='nt' and not Path('/proc').is_dir():
        try:_descendants(os.getpid())
        except (OSError,subprocess.TimeoutExpired) as exc:
            raise PermissionError('Validation needs local process-list access to clean up timed-out fixtures') from exc
    if capture_output:
        if stdout is not None or stderr is not None:raise ValueError('capture_output conflicts with streams')
        stdout=stderr=subprocess.PIPE
    options={'start_new_session':True} if os.name!='nt' else {'creationflags':subprocess.CREATE_NEW_PROCESS_GROUP}
    if text:
        options['encoding'] = 'utf-8'
    with subprocess.Popen(argv,cwd=cwd,env=env,text=text,stdin=subprocess.PIPE if input is not None else None,
                          stdout=stdout,stderr=stderr,**options) as process:
        try:
            output,error=process.communicate(input,timeout=timeout)
        except subprocess.TimeoutExpired:
            _kill_tree(process)
            output,error=process.communicate(timeout=5)
            raise subprocess.TimeoutExpired(argv,timeout,output=output,stderr=error) from None
        return subprocess.CompletedProcess(argv,process.returncode,output,error)
