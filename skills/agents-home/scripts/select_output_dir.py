"""Choose a local output directory for a working skill."""
import argparse
import json
from pathlib import Path

from artifact_paths import configure_stdio, resolve_artifact_dir, resolve_persistent_dir


def main():
    configure_stdio()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', help='Absolute destination specified by the user')
    parser.add_argument('--project-output-dir', help='Absolute destination from the project and task rules')
    parser.add_argument('--skill', help='Working skill name for the default destination')
    parser.add_argument('--scope', help='Operation scope for the default destination')
    parser.add_argument('--project-root', help='Absolute project directory from the task context')
    parser.add_argument('--persistent', action='store_true', help='Use persistent storage for the default destination')
    args = parser.parse_args()

    for option, path, source in (
        ('--output-dir', args.output_dir, 'explicit'),
        ('--project-output-dir', args.project_output_dir, 'project-rule'),
    ):
        if path is not None:
            if not Path(path).is_absolute():
                parser.error(f'{option} must be absolute')
            print(json.dumps({'output_dir': path, 'source': source}))
            return

    if not (args.skill and args.scope and args.project_root):
        parser.error('--skill, --scope and --project-root are required for the default destination')
    if not Path(args.project_root).is_absolute():
        parser.error('--project-root must be absolute')
    try:
        if args.persistent:
            result = resolve_persistent_dir(args.skill, args.scope, args.project_root)
            output_dir = result['persistent_dir']
        else:
            result = resolve_artifact_dir(args.skill, args.scope, args.project_root)
            output_dir = result['output_dir']
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps({'output_dir': output_dir, 'source': result['source']}))


if __name__ == '__main__':
    main()
