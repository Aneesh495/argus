"""Check the public topology command with a multi-trace OTLP export."""

import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[2]


class TopologyCliTest(unittest.TestCase):
    def test_spans_are_scoped_to_their_trace(self):
        def span(trace, span_id, parent, name):
            return {
                "traceId": trace,
                "spanId": span_id,
                "parentSpanId": parent,
                "name": name,
                "startTimeUnixNano": "1000000",
                "endTimeUnixNano": "3000000",
            }

        def resource(service, spans):
            return {"resource": {"attributes": [
                {"key": "service.name", "value": {"stringValue": service}},
            ]}, "scopeSpans": [{"spans": spans}]}

        first = "11" * 16
        second = "22" * 16
        shared = "33" * 8
        payload = {"resourceSpans": [
            resource("alpha", [span(first, shared, "", "alpha root"),
                               span(first, "44" * 8, shared, "alpha child")]),
            resource("beta", [span(second, shared, "", "beta root"),
                              span(second, "55" * 8, shared, "beta child")]),
        ]}
        with TemporaryDirectory() as tmp:
            trace = Path(tmp) / "traces.json"
            trace.write_text(json.dumps(payload), encoding="utf-8")
            result = subprocess.run(
                [sys.executable, "-m", "argus.cli", "topology", str(trace)],
                env={**os.environ, "PYTHONPATH": str(ROOT / "python")},
                cwd=tmp, capture_output=True, text=True, timeout=10,
            )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines()[1:5], [
            "`-- [alpha] alpha root (2.00 ms)",
            "    `-- [alpha] alpha child (2.00 ms)",
            "`-- [beta] beta root (2.00 ms)",
            "    `-- [beta] beta child (2.00 ms)",
        ])


    def test_bench_and_zoo_propagate_the_runner_exit(self):
        with TemporaryDirectory() as tmp:
            runner = Path(tmp) / "swipl"
            runner.write_text('#!/bin/sh\nexit "$ARGUS_TEST_STATUS"\n', encoding="utf-8")
            runner.chmod(0o755)
            for command in ("bench", "zoo"):
                for status in ("0", "7"):
                    with self.subTest(command=command, status=status):
                        result = subprocess.run(
                            [sys.executable, "-m", "argus.cli", command],
                            env={**os.environ, "PATH": tmp, "ARGUS_TEST_STATUS": status,
                                 "PYTHONPATH": str(ROOT / "python")},
                            cwd=tmp, capture_output=True, text=True, timeout=10,
                        )
                        self.assertEqual(result.returncode, int(status), result.stderr)


if __name__ == "__main__":
    unittest.main()
