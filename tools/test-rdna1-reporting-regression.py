import runpy
import tempfile
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parent
memory = runpy.run_path(str(BASE / "memory-lifecycle.py"))
perf = runpy.run_path(str(BASE / "perf-compare.py"))


class Regression(unittest.TestCase):
    def test_utf16_bomless_and_bom_and_utf8_equivalent(self):
        line = "2026-12-18T12:10:00Z INFO session watch (on): minute 1: in the world 20 fps; the card's own in use 5620, its budget 4710\n"
        reference = memory["sample_sessions"](line.encode())
        self.assertEqual(reference[0][0]["budget_mib"],4710)
        for enc in ("utf-16-le","utf-16-be","utf-16","utf-8-sig"):
            with self.subTest(enc=enc):
                self.assertEqual(memory["sample_sessions"](line.encode(enc)),reference)

    def test_sparse_odd_window_does_not_publish_median(self):
        points = [{"minute": i, "fps": 20} for i in range(6)]
        for idx in (0, 3):
            points[idx]["budget_mib"] = 4000
        self.assertNotIn("budget_mib", memory["report"](points,warmup=0,window=3)["metrics"])
        for idx in (2, 5):
            points[idx]["budget_mib"] = 4000
        self.assertIn("budget_mib", memory["report"](points,warmup=0,window=3)["metrics"])

    def test_counter_reset_inside_scored_interval_with_recovery(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/"report.csv"
            path.write_text("elapsed_us,window,frame_us,native_present_ok_total\n10,1,10,2\n20,1,10,4\n30,1,10,0\n40,1,10,5\n")
            with self.assertRaisesRegex(ValueError, "counter reset: native_present_ok_total"):
                perf["analyze"](path,start=0)

if __name__ == "__main__":
    unittest.main()
