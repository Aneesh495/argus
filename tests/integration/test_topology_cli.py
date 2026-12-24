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
    def test_invalid_json_has_a_cli_diagnostic_instead_of_a_traceback(self):
        for command in ("topology", "flamegraph"):
            with self.subTest(command=command), TemporaryDirectory() as tmp:
                trace = Path(tmp) / "partial.json"
                trace.write_text('{"resourceSpans":', encoding="utf-8")
                result = subprocess.run(
                    [sys.executable, "-m", "argus.cli", command, str(trace)],
                    env={**os.environ, "PYTHONPATH": str(ROOT / "python")},
                    cwd=tmp, capture_output=True, text=True, timeout=10,
                )
                self.assertEqual(result.returncode, 1)
                self.assertIn("argus: invalid trace JSON at line 1", result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                self.assertEqual(result.stdout, "")

    def test_flamegraph_renders_jaeger_export_with_processes_and_microseconds(self):
        def span(name, start, duration, error=False):
            return {"spanID": name, "operationName": name, "startTime": start,
                    "duration": duration, "processID": "p1",
                    "tags": [{"key": "error", "type": "bool", "value": error}]}

        alpha = {"processes": {"p1": {"serviceName": "alpha"}},
                 "spans": [span("first", 1000, 2000)]}
        beta = {"processes": {"p1": {"serviceName": "beta"}},
                "spans": [span("second", 2000, 3000, True)]}
        with TemporaryDirectory() as tmp:
            trace = Path(tmp) / "jaeger.json"
            for payload in ({"data": [alpha, beta]}, beta):
                with self.subTest(wrapped="data" in payload):
                    trace.write_text(json.dumps(payload), encoding="utf-8")
                    result = subprocess.run(
                        [sys.executable, "-m", "argus.cli", "flamegraph", str(trace)],
                        env={**os.environ, "PYTHONPATH": str(ROOT / "python")},
                        cwd=tmp, capture_output=True, text=True, timeout=10,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn("beta", result.stdout)
                    self.assertIn("second", result.stdout)
                    self.assertIn("[ERR]", result.stdout)
                    self.assertIn("3.00ms", result.stdout)
                    if "data" in payload:
                        self.assertIn("alpha", result.stdout)
                        self.assertIn("first", result.stdout)
                        self.assertIn("Trace Duration: 4.00 ms | Span Count: 2", result.stdout)
                    else:
                        self.assertIn("Trace Duration: 3.00 ms | Span Count: 1", result.stdout)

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


    def test_deep_trace_renders_without_python_recursion_limit(self):
        spans = [
            {"traceId": "11" * 16, "spanId": f"{i:016x}",
             "parentSpanId": f"{i - 1:016x}" if i > 1 else "",
             "name": f"span-{i}"}
            for i in range(1, 1051)
        ]
        with TemporaryDirectory() as tmp:
            trace = Path(tmp) / "deep.json"
            trace.write_text(json.dumps({"resourceSpans": [
                {"scopeSpans": [{"spans": spans}]},
            ]}), encoding="utf-8")
            result = subprocess.run(
                [sys.executable, "-m", "argus.cli", "topology", str(trace)],
                env={**os.environ, "PYTHONPATH": str(ROOT / "python")},
                cwd=tmp, capture_output=True, text=True, timeout=10,
            )
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = result.stdout.splitlines()
        self.assertEqual(len(lines), 1052)
        self.assertEqual(lines[1], "`-- [unknown] span-1 (0.00 ms)")
        self.assertEqual(lines[-2], "    " * 1049 + "`-- [unknown] span-1050 (0.00 ms)")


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

    def test_diagnose_without_an_explanation_fails_the_cli(self):
        with TemporaryDirectory() as tmp:
            runner = Path(tmp) / "swipl"
            trace = Path(tmp) / "trace.json"
            trace.write_text("{}")
            runner.write_text("#!/bin/sh\nprintf '%s\\n' 'engine produced no result'\n")
            runner.chmod(0o755)
            result = subprocess.run(
                [sys.executable, "-m", "argus.cli", "diagnose", str(trace)],
                cwd=tmp, env={**os.environ, "PATH": tmp, "ARGUS_REPO_ROOT": str(ROOT),
                              "PYTHONPATH": str(ROOT / "python")},
                capture_output=True, text=True, timeout=10,
            )
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("No diagnostic explanation", result.stderr)
        self.assertIn("engine produced no result", result.stderr)

    def test_invalid_span_graph_never_silently_omits_components(self):
        def span(id, parent):
            return {"traceId": "11" * 16, "spanId": id,
                    "parentSpanId": parent, "name": id}
        cases = [
            ([span("a", "a")], "cycle"),
            ([span("root", ""), span("a", "b"), span("b", "a")], "cycle"),
            ([span("a", ""), span("a", "")], "duplicate"),
        ]
        with TemporaryDirectory() as tmp:
            trace = Path(tmp) / "invalid.json"
            for spans, diagnostic in cases:
                with self.subTest(diagnostic=diagnostic, spans=spans):
                    trace.write_text(json.dumps({"resourceSpans": [
                        {"scopeSpans": [{"spans": spans}]}
                    ]}))
                    result = subprocess.run(
                        [sys.executable, "-m", "argus.cli", "topology", str(trace)],
                        env={**os.environ, "PYTHONPATH": str(ROOT / "python")},
                        cwd=tmp, capture_output=True, text=True, timeout=10,
                    )
                    self.assertEqual(result.returncode, 1)
                    self.assertIn(diagnostic, result.stderr)
                    self.assertNotIn("Traceback", result.stderr)
                    self.assertEqual(result.stdout, "")


if __name__ == "__main__":
    unittest.main()
