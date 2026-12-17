import io
import os
import tempfile
import unittest

from contextlib import redirect_stderr
from unittest.mock import patch

from django.test import SimpleTestCase

from hat.tests.runner import (
    DurationsDiscoverRunner,
    DurationsTextTestResult,
    RecordedDuration,
    TimedParallelTestSuite,
    TimedRemoteTestRunner,
    TimedTextTestResult,
    format_markdown_report,
    slowest_classes,
    slowest_tests,
)


# perf_counter() calls: stopwatch created, start A, stop A, start B, stop B.
# A: test 2 s, wall 3 s (1 s before it started); B: test 4 s, wall 11 s (7 s of class setup before it).
PERF_COUNTER_VALUES = [0, 1, 3, 10, 14]
CLASS_NAME = "hat.tests.test_runner.BelgiumTests"


def build_suite():
    """Two tests of one class, built here so the test loader doesn't run them on their own."""

    class BelgiumTests(unittest.TestCase):
        def test_a(self):
            pass

        def test_b(self):
            pass

    BelgiumTests.__module__ = "hat.tests.test_runner"
    BelgiumTests.__qualname__ = "BelgiumTests"
    return unittest.TestSuite([BelgiumTests("test_a"), BelgiumTests("test_b")])


def duration(test_id, class_name, test_seconds, wall_seconds):
    return RecordedDuration(test_id, class_name, test_seconds, wall_seconds)


EXPECTED_DURATIONS = [
    duration(f"{CLASS_NAME}.test_a", CLASS_NAME, 2, 3),
    duration(f"{CLASS_NAME}.test_b", CLASS_NAME, 4, 11),
]


class TimingTestCase(SimpleTestCase):
    @patch("hat.tests.runner.perf_counter", side_effect=PERF_COUNTER_VALUES)
    def test_main_process_times_each_test(self, _):
        result = TimedTextTestResult(io.StringIO(), descriptions=False, verbosity=0)

        build_suite().run(result)

        self.assertEqual(result.durations, EXPECTED_DURATIONS)

    @patch("hat.tests.runner.perf_counter", side_effect=PERF_COUNTER_VALUES)
    def test_parallel_worker_sends_durations_as_events(self, _):
        result = TimedRemoteTestRunner().run(build_suite())

        duration_events = [event for event in result.events if event[0] == "addDuration"]
        self.assertEqual(duration_events, [("addDuration", 0, 2, 3), ("addDuration", 1, 4, 11)])

    def test_main_process_only_collects_durations_with_parallel(self):
        """With --parallel, start/stop events are replayed afterwards: timing them would record ~0 s."""
        result = DurationsTextTestResult(io.StringIO(), descriptions=False, verbosity=0)
        test_a, test_b = build_suite()

        result.startTest(test_a)
        result.stopTest(test_a)
        result.addDuration(test_b, 4, 11)

        self.assertEqual(result.durations, [EXPECTED_DURATIONS[1]])


class ReportTestCase(SimpleTestCase):
    durations = [
        duration("belgium.BrusselsTests.test_slow", "belgium.BrusselsTests", 5, 6),
        duration("belgium.BrusselsTests.test_fast", "belgium.BrusselsTests", 1, 1),
        duration("france.ParisTests.test_setup_heavy", "france.ParisTests", 2, 20),
        duration("france.LyonTests.test_quick", "france.LyonTests", 0.5, 0.5),
    ]

    def test_slowest_classes_sum_wall_seconds_per_class(self):
        self.assertEqual(
            slowest_classes(self.durations, 2),
            [("france.ParisTests", 20, 1), ("belgium.BrusselsTests", 7, 2)],
        )

    def test_slowest_tests_rank_by_test_seconds(self):
        self.assertEqual(
            [duration.test_id for duration in slowest_tests(self.durations, 2)],
            ["belgium.BrusselsTests.test_slow", "france.ParisTests.test_setup_heavy"],
        )

    def test_markdown_report(self):
        """Total: 6 + 1 + 20 + 0.5 = 27.5 s of wall time."""
        self.assertEqual(
            format_markdown_report(self.durations, 1, elapsed_seconds=10),
            "### Test durations\n"
            "\n"
            "4 tests, 27.50s summed over all processes (10.00s elapsed).\n"
            "\n"
            "#### Slowest 1 test classes\n"
            "\n"
            "Includes setUpClass / setUpTestData.\n"
            "\n"
            "| Seconds | % of total | Tests | Class |\n"
            "| ---: | ---: | ---: | --- |\n"
            "| 20.00 | 72.7% | 1 | `france.ParisTests` |\n"
            "\n"
            "#### Slowest 1 tests\n"
            "\n"
            "| Seconds | % of total | Test |\n"
            "| ---: | ---: | --- |\n"
            "| 5.00 | 18.2% | `belgium.BrusselsTests.test_slow` |\n",
        )

    def test_zero_total_time_gives_zero_percent(self):
        instant = [duration("belgium.BrusselsTests.test_instant", "belgium.BrusselsTests", 0, 0)]

        report = format_markdown_report(instant, 1, elapsed_seconds=0)

        self.assertIn("| 0.00 | 0.0% | 1 | `belgium.BrusselsTests` |", report)
        self.assertIn("| 0.00 | 0.0% | `belgium.BrusselsTests.test_instant` |", report)


class DurationsDiscoverRunnerTestCase(SimpleTestCase):
    @patch.dict(os.environ, {"CI": "true"})
    def test_reports_by_default_in_ci(self):
        self.assertEqual(DurationsDiscoverRunner().durations, 30)

    @patch.dict(os.environ, {}, clear=True)
    def test_silent_by_default_outside_ci(self):
        self.assertEqual(DurationsDiscoverRunner().durations, 0)

    @patch.dict(os.environ, {"CI": "true"})
    def test_durations_option_wins_over_ci_default(self):
        self.assertEqual(DurationsDiscoverRunner(durations=0).durations, 0)

    @patch("hat.tests.runner.monotonic", side_effect=[100, 130])
    @patch("hat.tests.runner.perf_counter", side_effect=PERF_COUNTER_VALUES)
    def test_run_suite_prints_report_and_writes_github_summary(self, *_):
        with (
            tempfile.NamedTemporaryFile("r", suffix=".md") as summary,
            patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": summary.name}),
        ):
            stderr = io.StringIO()
            with redirect_stderr(stderr):
                result = DurationsDiscoverRunner(durations=1, verbosity=0).run_suite(build_suite())

            self.assertTrue(result.wasSuccessful())
            # The report follows the run's own "Ran 2 tests ... OK" output.
            output = stderr.getvalue()
            report = output[output.index("\nTotal:") :]
            # Total: 3 + 11 = 14 s, all in one class; test_b alone is 4 s.
            self.assertEqual(
                report,
                "\n"
                "Total: 2 tests, 14.00s summed over all processes (30.00s elapsed)\n"
                "\n"
                "Slowest 1 test classes (incl. setUpClass / setUpTestData):\n"
                f"   14.00s 100.0%  {CLASS_NAME} (2 tests)\n"
                "\n"
                "Slowest 1 tests (setUp + test + tearDown):\n"
                f"    4.00s  28.6%  {CLASS_NAME}.test_b\n",
            )
            self.assertIn(f"| 14.00 | 100.0% | 2 | `{CLASS_NAME}` |", summary.read())

    @patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": "/nonexistent/summary.md"})
    def test_run_suite_reports_nothing_without_durations(self):
        stderr = io.StringIO()
        with redirect_stderr(stderr):
            DurationsDiscoverRunner(durations=0, verbosity=0).run_suite(build_suite())

        self.assertNotIn("Slowest", stderr.getvalue())
        # The inner run's output is captured, not mixed into the output of the real test run
        self.assertIn("Ran 2 tests", stderr.getvalue())

    def test_run_suite_lets_parallel_workers_time_the_tests(self):
        """The main process only collects worker durations: timing the replayed events would record ~0 s."""
        runner = DurationsDiscoverRunner(durations=0, verbosity=0)
        parallel_suite = TimedParallelTestSuite(list(build_suite()), processes=2)

        with patch("hat.tests.runner.TextTestRunner") as text_test_runner:
            runner.run_suite(build_suite())
            runner.run_suite(parallel_suite)

        result_classes = [call.kwargs["resultclass"] for call in text_test_runner.call_args_list]
        self.assertEqual(result_classes, [TimedTextTestResult, DurationsTextTestResult])
