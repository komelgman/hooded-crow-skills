"""Run one unittest collection in its own process and write a machine-readable outcome."""
import argparse
import json
from pathlib import Path
import sys
import unittest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--start', required=True)
    parser.add_argument('--report', required=True)
    args = parser.parse_args()
    start = Path(args.start).resolve()
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    sys.path.insert(0, str(start.parent))
    suite = unittest.TestLoader().discover(str(start), pattern='test_*.py')
    collected = suite.countTestCases()
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    report = {'collected': collected, 'tests_run': result.testsRun,
              'failed': len(result.failures) + len(result.errors),
              'skipped': [{'id': test.id(), 'reason': reason} for test, reason in result.skipped],
              'unexpected_successes': len(result.unexpectedSuccesses)}
    Path(args.report).write_text(json.dumps(report), encoding='utf-8')
    return 0 if result.wasSuccessful() else 1


if __name__ == '__main__': raise SystemExit(main())
