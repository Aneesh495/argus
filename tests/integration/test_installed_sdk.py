"""Build the SDK wheel and exercise its console command off-tree."""

import json
import os
import shutil
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
import venv

ROOT = Path(__file__).resolve().parents[2]


class InstalledSdkTest(unittest.TestCase):
    def test_detached_wheel(self):
        with TemporaryDirectory() as directory:
            temp = Path(directory)
            env = {key: value for key, value in os.environ.items()
                   if key not in ("PYTHONPATH", "ARGUS_REPO_ROOT")}
            env["PIP_NO_INDEX"] = "1"
            venv.EnvBuilder(with_pip=True).create(temp / "venv")
            bin_dir = temp / "venv" / ("Scripts" if os.name == "nt" else "bin")
            python = bin_dir / "python"
            cli = bin_dir / "argus"

            def run(*args):
                return subprocess.run(args, cwd=temp, env=env, capture_output=True,
                                      text=True, timeout=60)

            source = temp / "source"
            source.mkdir()
            for name in ("README.md", "pyproject.toml"):
                path = ROOT / "python" / name
                if path.is_file():
                    shutil.copyfile(path, source / name)
            shutil.copytree(ROOT / "python" / "argus", source / "argus",
                            ignore=shutil.ignore_patterns("__pycache__"))
            result = run(sys.executable, "-m", "pip", "wheel", "--no-deps",
                         "--no-build-isolation", "--wheel-dir", directory,
                         str(source))
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            wheel, = temp.glob("argus_rca-*.whl")
            result = run(python, "-m", "pip", "install", wheel)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            trace = temp / "trace.json"
            trace.write_text("{}", encoding="utf-8")
            result = run(cli, "flamegraph", trace)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("No spans found", result.stdout)
            trace.write_text(json.dumps({"data": [{
                "processes": {"p1": {"serviceName": "installed-jaeger"}},
                "spans": [{"spanID": "1", "operationName": "sample", "processID": "p1",
                           "startTime": 1000, "duration": 2000}],
            }]}), encoding="utf-8")
            result = run(cli, "flamegraph", trace)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("installed-jaeger", result.stdout)
            self.assertIn("Trace Duration: 2.00 ms | Span Count: 1", result.stdout)
            result = run(cli, "bench")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("ARGUS_REPO_ROOT", result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            env["ARGUS_REPO_ROOT"] = str(ROOT)
            result = run(python, "-c",
                         "from argus import ArgusClient; print(ArgusClient().repo_root)")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(Path(result.stdout.strip()), ROOT)


if __name__ == "__main__":
    unittest.main()
