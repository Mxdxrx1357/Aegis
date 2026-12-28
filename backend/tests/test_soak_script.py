"""Unit tests for the long-duration soak script helpers (Phase 11)."""

import importlib.util
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest import mock

SCRIPT_PATH = Path(__file__).resolve().parents[2] / "scripts" / "soak.py"
spec = importlib.util.spec_from_file_location("soak_script", SCRIPT_PATH)
soak = importlib.util.module_from_spec(spec)
spec.loader.exec_module(soak)

METRICS_BODY = "\n".join(
    [
        "# HELP aegis_process_resident_memory_bytes Resident memory.",
        "# TYPE aegis_process_resident_memory_bytes gauge",
        "aegis_process_resident_memory_bytes 1048576",
        "# TYPE aegis_process_threads gauge",
        "aegis_process_threads 12",
        "aegis_process_cpu_seconds_total 3.500",
        "",
    ]
)


def make_sample(*, memory=1000, threads=10, cpu=1.0, ok=True, failure=None):
    return {
        "elapsed": 0.0,
        "ok": ok,
        "health_ok": ok,
        "ready_ok": ok,
        "metrics_ok": ok,
        "failure": failure,
        "memory_bytes": memory,
        "threads": threads,
        "cpu_seconds": cpu,
    }


class ParseMetricsTests(unittest.TestCase):
    def test_parses_process_metrics_and_ignores_comments(self):
        values = soak.parse_metrics(METRICS_BODY)
        self.assertEqual(values[soak.MEMORY_METRIC], 1048576.0)
        self.assertEqual(values[soak.THREADS_METRIC], 12.0)
        self.assertEqual(values[soak.CPU_METRIC], 3.5)

    def test_strips_labels_and_sums_series_with_the_same_name(self):
        body = "\n".join(
            [
                'aegis_http_requests_total{method="GET",path="/healthz/"} 3',
                'aegis_http_requests_total{method="GET",path="/readyz/"} 4',
                'aegis_http_requests_total{method="POST", note="two words"} 5',
            ]
        )
        self.assertEqual(soak.parse_metrics(body)["aegis_http_requests_total"], 12.0)

    def test_ignores_unparsable_lines(self):
        body = "\n".join(
            [
                "no_value_here",
                "metric_with_text notanumber",
                'metric_unclosed{label="x" 5',
                "  ",
                'metric_ok{label="x"} 2',
            ]
        )
        self.assertEqual(soak.parse_metrics(body), {"metric_ok": 2.0})

    def test_parses_scientific_notation_and_trailing_timestamp(self):
        values = soak.parse_metrics("metric 1.5e+06 1700000000\n")
        self.assertEqual(values["metric"], 1500000.0)


class SummarizeTests(unittest.TestCase):
    def test_clean_samples_report_drift_and_ok(self):
        samples = [
            make_sample(memory=1000, threads=10, cpu=1.0),
            make_sample(memory=1200, threads=11, cpu=1.5),
            make_sample(memory=1500, threads=12, cpu=2.0),
        ]
        summary = soak.summarize(
            samples, max_memory_growth_bytes=1024, max_thread_growth=2
        )
        self.assertTrue(summary["ok"])
        self.assertEqual(summary["reasons"], [])
        self.assertEqual(summary["samples"], 3)
        self.assertEqual(summary["checks"], 9)
        self.assertEqual(summary["failures"], 0)
        self.assertIsNone(summary["first_failure"])
        self.assertEqual(summary["memory_start"], 1000)
        self.assertEqual(summary["memory_end"], 1500)
        self.assertEqual(summary["memory_peak"], 1500)
        self.assertEqual(summary["memory_growth"], 500)
        self.assertEqual(summary["threads_start"], 10)
        self.assertEqual(summary["threads_end"], 12)
        self.assertEqual(summary["threads_peak"], 12)
        self.assertEqual(summary["threads_growth"], 2)
        self.assertAlmostEqual(summary["cpu_delta"], 1.0)

    def test_failed_checks_beyond_limit_fail_the_summary(self):
        samples = [
            make_sample(),
            make_sample(ok=False, failure="GET /readyz/ -> status=503"),
        ]
        summary = soak.summarize(samples)
        self.assertFalse(summary["ok"])
        self.assertEqual(summary["failures"], 1)
        self.assertEqual(summary["first_failure"], "GET /readyz/ -> status=503")
        self.assertIn("1 failed check(s) (limit 0)", summary["reasons"])
        tolerated = soak.summarize(samples, max_failures=1)
        self.assertTrue(tolerated["ok"])
        self.assertEqual(tolerated["first_failure"], "GET /readyz/ -> status=503")

    def test_memory_growth_above_limit_fails_and_equal_limit_passes(self):
        samples = [make_sample(memory=1000), make_sample(memory=5000)]
        over = soak.summarize(samples, max_memory_growth_bytes=3000)
        self.assertFalse(over["ok"])
        self.assertEqual(
            over["reasons"],
            ["memory grew by 4000 bytes (limit 3000)"],
        )
        at_limit = soak.summarize(samples, max_memory_growth_bytes=4000)
        self.assertTrue(at_limit["ok"])

    def test_thread_growth_above_limit_fails_and_equal_limit_passes(self):
        samples = [make_sample(threads=10), make_sample(threads=15)]
        over = soak.summarize(samples, max_thread_growth=4)
        self.assertFalse(over["ok"])
        self.assertEqual(over["reasons"], ["threads grew by 5 (limit 4)"])
        self.assertTrue(soak.summarize(samples, max_thread_growth=5)["ok"])

    def test_negative_limits_disable_the_drift_checks(self):
        samples = [make_sample(memory=1000, threads=10), make_sample(memory=10**9, threads=500)]
        summary = soak.summarize(
            samples, max_memory_growth_bytes=-1, max_thread_growth=-1
        )
        self.assertTrue(summary["ok"])
        self.assertEqual(summary["threads_growth"], 490)

    def test_missing_metric_values_are_skipped(self):
        samples = [
            make_sample(memory=None, threads=None, cpu=None),
            make_sample(memory=1000, threads=10, cpu=1.0),
            make_sample(memory=1200, threads=11, cpu=1.5),
        ]
        summary = soak.summarize(samples, max_memory_growth_bytes=100)
        self.assertFalse(summary["ok"])
        self.assertEqual(summary["memory_start"], 1000)
        self.assertEqual(summary["memory_growth"], 200)
        self.assertEqual(summary["threads_start"], 10)
        self.assertEqual(summary["threads_growth"], 1)

    def test_missing_metrics_do_not_trigger_drift_reasons(self):
        samples = [make_sample(memory=None, threads=None, cpu=None)] * 2
        summary = soak.summarize(samples, max_memory_growth_bytes=1, max_thread_growth=0)
        self.assertTrue(summary["ok"])
        self.assertIsNone(summary["memory_start"])
        self.assertIsNone(summary["memory_growth"])
        self.assertIsNone(summary["threads_growth"])
        self.assertIsNone(summary["cpu_delta"])
        joined = "\n".join(soak.format_summary(summary))
        self.assertIn("Memory growth bytes: unavailable", joined)
        self.assertIn("Result: OK", joined)

    def test_empty_samples_fail_with_reason(self):
        summary = soak.summarize([])
        self.assertFalse(summary["ok"])
        self.assertEqual(summary["reasons"], ["no samples collected"])


class SampleCollectionTests(unittest.TestCase):
    def test_take_sample_reads_all_endpoints_and_parses_metrics(self):
        calls = []

        def fetcher(url, timeout):
            calls.append((url, timeout))
            if url.endswith("/metrics/"):
                return 200, METRICS_BODY
            return 200, "{}"

        sample = soak.take_sample(fetcher, "http://aegis.test", 3.0, elapsed=1.25)
        self.assertEqual(
            [url for url, _ in calls],
            [
                "http://aegis.test/healthz/",
                "http://aegis.test/readyz/",
                "http://aegis.test/metrics/",
            ],
        )
        self.assertTrue(all(timeout == 3.0 for _, timeout in calls))
        self.assertTrue(sample["ok"])
        self.assertIsNone(sample["failure"])
        self.assertEqual(sample["elapsed"], 1.25)
        self.assertEqual(sample["memory_bytes"], 1048576.0)
        self.assertEqual(sample["threads"], 12.0)
        self.assertEqual(sample["cpu_seconds"], 3.5)

    def test_take_sample_reports_non_success_and_network_failures(self):
        def fetcher(url, timeout):
            if url.endswith("/readyz/"):
                return 503, ""
            if url.endswith("/metrics/"):
                return 0, "connection refused"
            return 200, "{}"

        sample = soak.take_sample(fetcher, "http://aegis.test", 1.0)
        self.assertFalse(sample["ok"])
        self.assertTrue(sample["health_ok"])
        self.assertFalse(sample["ready_ok"])
        self.assertFalse(sample["metrics_ok"])
        self.assertEqual(sample["failure"], "GET /readyz/ -> status=503")
        self.assertIsNone(sample["memory_bytes"])

        def offline(url, timeout):
            return 0, "connection refused"

        sample = soak.take_sample(offline, "http://aegis.test", 1.0)
        self.assertEqual(
            sample["failure"], "GET /healthz/ -> connection refused"
        )

    def test_collect_samples_runs_until_duration_with_injected_clock(self):
        state = {"now": 0.0, "sleeps": []}

        def clock():
            return state["now"]

        def sleep(seconds):
            state["sleeps"].append(seconds)
            state["now"] += seconds

        def fetcher(url, timeout):
            if url.endswith("/metrics/"):
                return 200, METRICS_BODY
            return 200, "{}"

        samples = soak.collect_samples(
            "http://aegis.test",
            10.0,
            4.0,
            2.0,
            fetcher=fetcher,
            clock=clock,
            sleep=sleep,
        )
        self.assertEqual(len(samples), 4)
        self.assertEqual(state["sleeps"], [4.0, 4.0, 2.0])
        self.assertEqual(
            [sample["elapsed"] for sample in samples], [0.0, 4.0, 8.0, 10.0]
        )
        self.assertTrue(all(sample["ok"] for sample in samples))

    def test_format_summary_lists_drift_and_failure_reasons(self):
        samples = [make_sample(memory=1000), make_sample(memory=2000)]
        summary = soak.summarize(samples, max_memory_growth_bytes=100)
        lines = soak.format_summary(summary)
        self.assertIn("Samples: 2", lines)
        self.assertIn("Checks: 6", lines)
        self.assertIn("Memory growth bytes: 1000", lines)
        self.assertIn("Result: FAILED", lines)
        self.assertIn("Reason: memory grew by 1000 bytes (limit 100)", lines)

    def test_main_returns_zero_for_clean_samples(self):
        out = StringIO()
        samples = [make_sample(memory=1000), make_sample(memory=1100)]
        with mock.patch.object(soak, "collect_samples", return_value=samples), \
                redirect_stdout(out):
            code = soak.main(["--base-url", "http://aegis.test/", "--duration", "1"])
        self.assertEqual(code, 0)
        self.assertIn("Result: OK", out.getvalue())
        self.assertIn("Memory growth bytes: 100", out.getvalue())

    def test_main_returns_nonzero_when_a_limit_is_exceeded(self):
        out = StringIO()
        samples = [make_sample(memory=1000), make_sample(memory=2000)]
        with mock.patch.object(soak, "collect_samples", return_value=samples), \
                redirect_stdout(out):
            code = soak.main(
                [
                    "--base-url",
                    "http://aegis.test",
                    "--duration",
                    "1",
                    "--max-memory-growth-mb",
                    "0",
                ]
            )
        self.assertEqual(code, 1)
        self.assertIn("Result: FAILED", out.getvalue())

    def test_main_rejects_invalid_intervals(self):
        with self.assertRaises(SystemExit) as caught:
            soak.main(["--duration", "0"])
        self.assertIn("--duration", str(caught.exception))

    def test_main_collect_samples_receives_stripped_base_url(self):
        seen = {}

        def fake_collect(base_url, duration, interval, timeout):
            seen["args"] = (base_url, duration, interval, timeout)
            return [make_sample(memory=1000), make_sample(memory=1000)]

        with mock.patch.object(soak, "collect_samples", side_effect=fake_collect), \
                redirect_stdout(StringIO()):
            code = soak.main(
                [
                    "--base-url",
                    "http://aegis.test/",
                    "--duration",
                    "12",
                    "--interval",
                    "3",
                    "--timeout",
                    "4",
                ]
            )
        self.assertEqual(code, 0)
        self.assertEqual(seen["args"], ("http://aegis.test", 12.0, 3.0, 4.0))


if __name__ == "__main__":
    unittest.main()
