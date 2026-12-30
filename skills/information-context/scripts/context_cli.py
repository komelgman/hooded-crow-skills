"""Small adapters for standalone commands that share the execution envelope."""
import json
import sys

from context_support import configure_stdio, result_envelope


def execute(parser, operation, argv, run, *, effects=(), defaults=None, recovery=None):
    configure_stdio()
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("--describe", action="store_true", help="Describe without opening any data")
    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments == ["--describe"]:
        info = {"schema_version": "1.0", "operation": operation,
                "arguments": [{"name": flag} for action in parser._actions for flag in action.option_strings
                              if flag.startswith("--") and flag not in ("--help", "--describe")],
                "defaults": {"format": "text", **(defaults or {})}, "side_effects": list(effects),
                "exit_codes": {"success": 0, "incomplete_or_invalid": 1, "invalid_arguments": 2}}
        print(json.dumps(info, ensure_ascii=False))
        return 0
    args = parser.parse_args(arguments)
    if args.describe:
        parser.error("--describe must be used alone")
    options = json.loads(json.dumps({k: v for k, v in vars(args).items() if k != "describe"},
                                    default=str))
    try:
        result = run(args)
        problems = result.pop("_errors", [])
        result_data = result_envelope(options, operation=operation, result=result, errors=problems,
                                      count=result.get("files_written", 0), size=result.get("bytes_written", 0))
    except (OSError, ValueError) as error:
        result_data = result_envelope(options, operation=operation, error=error, recovery=recovery)
    if args.format == "json":
        print(json.dumps(result_data, ensure_ascii=False))
    else:
        if result_data["result"]:
            print(json.dumps(result_data["result"], ensure_ascii=False, indent=2))
        for problem in result_data["errors"]:
            print(f"{operation}: {problem}", file=sys.stderr)
        if not result_data["complete"] and recovery:
            print(recovery, file=sys.stderr)
    return 0 if result_data["complete"] else 1
