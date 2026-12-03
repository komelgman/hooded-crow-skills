#!/usr/bin/env python3
"""One offline validation entry point for the standalone skill catalogue."""
from __future__ import annotations

import argparse
import json
import shlex
import subprocess
from pathlib import Path
import sys
import tempfile
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from common.skills import validation
from common.skills import test_environments
from common.skills.artifact_paths import prepare_output_dir, resolve_artifact_dir, finish_artifact_dir


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    selection=parser.add_mutually_exclusive_group(required=True)
    selection.add_argument('--all',action='store_true')
    selection.add_argument('--skill',action='append',dest='skills')
    selection.add_argument('--catalog-only',action='store_true')
    parser.add_argument('--root',type=Path,default=ROOT,help=argparse.SUPPRESS)
    parser.add_argument('--output-dir',type=Path)
    parser.add_argument('--installed-root',type=Path,help='Read-only verification of this catalogue in an agent discovery directory; use with --catalog-only')
    parser.add_argument('--format',choices=('text','json'),default='text')
    parser.add_argument('--strict-skips',action='store_true',help='Fail even on declared optional integration skips')
    parser.add_argument('--prepare',action='store_true',help='Prepare selected isolated test environments (may download dependencies)')
    parser.add_argument('--clean-envs',action='store_true',help='Remove unused test environments from the cache')
    parser.add_argument('--env-cache',type=Path,help='Test environment cache (default: .agents-home/skill-test-envs)')
    parser.add_argument('--timeout',type=int,default=240,help='Per-suite timeout in seconds')
    args=parser.parse_args(argv)
    try:
        if args.timeout<1: raise ValueError('timeout must be positive')
        root=args.root.resolve()
        registry=validation.load_registry(root)
        selected=list(registry) if args.all or args.catalog_only else args.skills
        if not selected or len(selected)!=len(set(selected)) or any(name not in registry for name in selected):
            raise ValueError('Select known, unique skill names')
        if args.installed_root and not args.catalog_only:
            raise ValueError('--installed-root requires --catalog-only')
        if args.catalog_only and (args.prepare or args.clean_envs):
            raise ValueError('--prepare and --clean-envs require --all or --skill')
        if args.prepare and args.clean_envs:
            raise ValueError('Choose either --prepare or --clean-envs')
        cache=(args.env_cache or root/'.agents-home/skill-test-envs').resolve()
        names=(['common'] if args.all else [])+selected
        if args.prepare:
            for name in names:
                print(f'Preparing {name}...',flush=True)
                test_environments.prepare(root,cache,name)
            return 0
        if args.clean_envs:
            removed=test_environments.clean_unused(root,cache,names,all_skills=args.all)
            print(f'Removed {removed} unused test environments')
            return 0
        if args.catalog_only:
            result={'skills':selected,'status':'PASSED','commands':sum(len(s['commands']) for s in registry.values())}
            if args.installed_root:
                installed=validation.check_installed_catalog(root,args.installed_root,registry)
                result.update(status=installed['status'],installed=installed)
            print(json.dumps(result))
            return 0 if result['status']=='PASSED' else 1
        managed=None
        if args.output_dir:
            output=prepare_output_dir(args.output_dir)
        else:
            managed=resolve_artifact_dir('skill-validation',datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S-')+__import__('uuid').uuid4().hex[:8],root)
            output=Path(managed['output_dir'])
        outcomes=[]
        for name in names:
            spec=registry.get(name,{'optional_skips':[]})
            destination=output/name
            destination.mkdir(exist_ok=True)
            python=test_environments.prepared_python(root,cache,name)
            if python is None:
                prepare='--all' if name=='common' else '--skill '+name
                if args.env_cache:
                    prepare+=' --env-cache '+shlex.quote(str(cache))
                outcome={'skill':name,'status':'MISSING_ENVIRONMENT','missing':['Run check_skills.py --prepare '+prepare], 'executed':0,'failed':0,'skipped':[]}
            elif name!='common' and sys.platform not in spec['platforms']:
                outcome={'skill':name,'status':'UNSUPPORTED_PLATFORM','platform':sys.platform,'executed':0,'failed':0,'skipped':[]}
            else:
                start=root/'common/skills/tests' if name=='common' else root/'skills'/name/spec['tests']
                suite=validation.execute_suite(start,destination/'suite',
                    allowed_skips=[] if args.strict_skips else spec['optional_skips'],timeout=args.timeout,python=python)
                outcome=dict(suite,skill=name)
                if name!='common':
                    with tempfile.TemporaryDirectory(prefix='skill-copy-') as temporary:
                        installation=validation.check_installed_copy(root/'skills'/name,spec,Path(temporary),python=python)
                        # Keep diagnostics after removing the installed package and temporary home.
                        log_path=destination/'installation.log'
                        log_path.write_text(Path(installation['log_path']).read_text(),encoding='utf-8')
                        installation['log_path']=str(log_path)
                    outcome['installation']=installation
                    if installation['status']!='PASSED':outcome['status']='FAILED'
            outcomes.append(outcome)
            if args.format=='text':
                print(f"{name}: {outcome['status']} executed={outcome['executed']} failures={outcome['failed']} skipped={len(outcome['skipped'])}",flush=True)
                for missing in outcome.get('missing',[]): print('  '+missing,flush=True)
                for skip in outcome['skipped']: print(f"  SKIP {skip['id']}: {skip['reason']}",flush=True)
                for error in outcome.get('installation',{}).get('errors',[]): print('  '+error,flush=True)
        result={'schema_version':1,'complete':all(o['status']=='PASSED' for o in outcomes),
                'suites':outcomes,'executed':sum(o['executed'] for o in outcomes),
                'failed':sum(o['failed'] for o in outcomes),'skipped':sum(len(o['skipped']) for o in outcomes)}
        report=output/'summary.json';report.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        if managed: finish_artifact_dir(output)
        if args.format=='json': print(json.dumps(result,ensure_ascii=False))
        else: print(f"Report: {report}")
        return 0 if result['complete'] else 1
    except (OSError,ValueError,KeyError,subprocess.CalledProcessError) as exc:
        if args.format=='json':print(json.dumps({'complete':False,'status':'VALIDATION_ERROR','error':str(exc)}))
        else:print(f'VALIDATION_ERROR: {exc}',file=sys.stderr)
        return 1


if __name__=='__main__':raise SystemExit(main())
