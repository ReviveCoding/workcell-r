from collections import Counter
from contextlib import ExitStack
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiments"))
import resume_global_viability as runner


class ResumeTests(unittest.TestCase):
    def test_interruption_corruption_protocol_and_completed_receipts(self):
        with tempfile.TemporaryDirectory() as directory, ExitStack() as mocks:
            out = Path(directory) / "run"
            calls = Counter()
            def parent(domain, seed, grid):
                calls[grid, seed] += 1
                if seed == 2 and sum(calls.values()) == 2:
                    raise KeyboardInterrupt
                return {"record": dict(domain=domain, parent=str(seed), classification="ok", outcome="completed",
                                       certificate_digest=f"hash-{grid}-{seed}", trace=[]), "controller_s": []}
            for key, value in dict(source_manifest=lambda: {"a":"b"}, fixtures=lambda: [], seed_audit=lambda: {},
                                   roster=lambda phase: [("nominal",1), ("nominal",2)],
                                   summary=lambda rows: dict(completed=len(rows), failed=0, future_information_uses=0,
                                                             classifications={"ok":len(rows)}), run_parent=parent).items():
                mocks.enter_context(patch.object(runner.study, key, value))
            with self.assertRaises(KeyboardInterrupt):
                runner.run(out)
            (out / "smoke-primary/2.json.gz").write_bytes(b"truncated")
            with runner.exclusive(out / ".writer.lock"), self.assertRaises(OSError):
                runner.run(out, resume=True)
            with patch.object(runner.study, "source_manifest", return_value={"changed":"yes"}):
                with self.assertRaisesRegex(ValueError, "protocol"):
                    runner.run(out, resume=True)
            with patch.dict(runner.study.GRIDS, primary=runner.study.GRIDS["fine"]):
                with self.assertRaisesRegex(ValueError, "protocol"):
                    runner.run(out, resume=True)
            runner.run(out, resume=True)
            self.assertEqual(calls["primary",1], 3)  # smoke, pilot and formal
            self.assertEqual(calls["primary",2], 4)  # plus the interrupted call
            completed = (out / "receipt.json").read_bytes()
            clean = Path(directory) / "fresh"
            runner.run(clean)
            self.assertEqual(json.loads(completed), json.loads((clean/"receipt.json").read_bytes()))
            with patch.object(runner.study, "run_parent", side_effect=AssertionError):
                runner.run(out, resume=True)
            self.assertEqual(completed, (out / "receipt.json").read_bytes())
            (out / "smoke-primary/1.json.gz").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "completed run"):
                runner.run(out, resume=True)
            self.assertEqual((out / "smoke-primary/1.json.gz").read_bytes(), b"changed")

    def test_legacy_run_is_untouched(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            with self.assertRaisesRegex(ValueError, "No restart protocol"):
                runner.run(path, resume=True)
            self.assertEqual(list(path.iterdir()), [])
