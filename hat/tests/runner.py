"""
`manage.py test` runner that reports the slowest test classes and tests.

Django 5.0 has `manage.py test --durations N`, but it needs Python 3.12; this is the same idea for
Django 4.2 / Python 3.9, on top of the RedGreen runner. Drop it when upgrading.

Each test is timed in the process that runs it (a parallel worker or the main process):
- test seconds: setUp + test + tearDown,
- wall seconds: since the previous test of that process ended, so the first test of a class also
  carries the class's setUpClass / setUpTestData. Summed per class, it gives the class's real cost.

The report gives the total test time (summed over all processes), then the slowest classes and tests with
their share of that total. It is printed when `--durations N` is given, or by default in CI (`CI` env var,
set by GitHub Actions); on GitHub it is also written to the job summary (`GITHUB_STEP_SUMMARY`).
"""

import os
import sys

from collections import defaultdict
from dataclasses import dataclass
from time import monotonic, perf_counter

from django.test.runner import ParallelTestSuite, RemoteTestResult, RemoteTestRunner
from redgreenunittest import TextTestResult, TextTestRunner
from redgreenunittest.django.runner import RedGreenDiscoverRunner


DEFAULT_CI_DURATIONS = 30


class Stopwatch:
    def __init__(self):
        self.previous_test_end = perf_counter()
        self.test_start = None

    def start_test(self):
        self.test_start = perf_counter()

    def stop_test(self):
        """Return (test seconds, wall seconds) of the test that just ended."""
        test_end = perf_counter()
        test_seconds = test_end - self.test_start
        wall_seconds = test_end - self.previous_test_end
        self.previous_test_end = test_end
        return test_seconds, wall_seconds


class TimedRemoteTestResult(RemoteTestResult):
    """Parallel worker side: sends each test's durations to the main process as an `addDuration` event."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.stopwatch = Stopwatch()

    def startTest(self, test):
        super().startTest(test)
        self.stopwatch.start_test()

    def stopTest(self, test):
        super().stopTest(test)
        self.events.append(("addDuration", self.test_index, *self.stopwatch.stop_test()))


class TimedRemoteTestRunner(RemoteTestRunner):
    resultclass = TimedRemoteTestResult


class TimedParallelTestSuite(ParallelTestSuite):
    runner_class = TimedRemoteTestRunner


@dataclass
class RecordedDuration:
    test_id: str
    class_name: str
    test_seconds: float
    wall_seconds: float


class DurationsTextTestResult(TextTestResult):
    """Main process side, with `--parallel`: collects the durations the workers send."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.durations = []

    def addDuration(self, test, test_seconds, wall_seconds):
        test_class = type(test)
        class_name = f"{test_class.__module__}.{test_class.__qualname__}"
        self.durations.append(RecordedDuration(test.id(), class_name, test_seconds, wall_seconds))


class TimedTextTestResult(DurationsTextTestResult):
    """Main process side, without `--parallel`: times the tests itself."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.stopwatch = Stopwatch()

    def startTest(self, test):
        super().startTest(test)
        self.stopwatch.start_test()

    def stopTest(self, test):
        super().stopTest(test)
        self.addDuration(test, *self.stopwatch.stop_test())


def slowest_classes(durations, count):
    """Return [(class name, wall seconds, number of tests)], slowest first."""
    wall_seconds_by_class = defaultdict(float)
    tests_by_class = defaultdict(int)
    for duration in durations:
        wall_seconds_by_class[duration.class_name] += duration.wall_seconds
        tests_by_class[duration.class_name] += 1
    slowest = sorted(wall_seconds_by_class.items(), key=lambda item: item[1], reverse=True)[:count]
    return [(class_name, seconds, tests_by_class[class_name]) for class_name, seconds in slowest]


def slowest_tests(durations, count):
    return sorted(durations, key=lambda duration: duration.test_seconds, reverse=True)[:count]


def total_seconds(durations):
    """Time spent running tests, summed over all processes (incl. class setup)."""
    return sum(duration.wall_seconds for duration in durations)


def percent(seconds, total):
    return 100 * seconds / total if total else 0


def format_text_report(durations, count, elapsed_seconds):
    total = total_seconds(durations)
    lines = [
        "",
        f"Total: {len(durations)} tests, {total:.2f}s summed over all processes ({elapsed_seconds:.2f}s elapsed)",
        "",
        f"Slowest {count} test classes (incl. setUpClass / setUpTestData):",
    ]
    for class_name, seconds, test_count in slowest_classes(durations, count):
        lines.append(f"{seconds:8.2f}s {percent(seconds, total):5.1f}%  {class_name} ({test_count} tests)")
    lines += ["", f"Slowest {count} tests (setUp + test + tearDown):"]
    for duration in slowest_tests(durations, count):
        seconds = duration.test_seconds
        lines.append(f"{seconds:8.2f}s {percent(seconds, total):5.1f}%  {duration.test_id}")
    return "\n".join(lines) + "\n"


def format_markdown_report(durations, count, elapsed_seconds):
    total = total_seconds(durations)
    lines = [
        "### Test durations",
        "",
        f"{len(durations)} tests, {total:.2f}s summed over all processes ({elapsed_seconds:.2f}s elapsed).",
        "",
        f"#### Slowest {count} test classes",
        "",
        "Includes setUpClass / setUpTestData.",
        "",
        "| Seconds | % of total | Tests | Class |",
        "| ---: | ---: | ---: | --- |",
    ]
    for class_name, seconds, test_count in slowest_classes(durations, count):
        lines.append(f"| {seconds:.2f} | {percent(seconds, total):.1f}% | {test_count} | `{class_name}` |")
    lines += [
        "",
        f"#### Slowest {count} tests",
        "",
        "| Seconds | % of total | Test |",
        "| ---: | ---: | --- |",
    ]
    for duration in slowest_tests(durations, count):
        seconds = duration.test_seconds
        lines.append(f"| {seconds:.2f} | {percent(seconds, total):.1f}% | `{duration.test_id}` |")
    return "\n".join(lines) + "\n"


class DurationsDiscoverRunner(RedGreenDiscoverRunner):
    parallel_test_suite = TimedParallelTestSuite

    def __init__(self, durations=None, **kwargs):
        super().__init__(**kwargs)
        if durations is None:
            durations = DEFAULT_CI_DURATIONS if os.environ.get("CI") else 0
        self.durations = durations

    @classmethod
    def add_arguments(cls, parser):
        super().add_arguments(parser)
        parser.add_argument(
            "--durations",
            type=int,
            metavar="N",
            help=f"Show the N slowest test classes and tests (default: {DEFAULT_CI_DURATIONS} in CI, 0 otherwise).",
        )

    def run_suite(self, suite, **kwargs):
        start = monotonic()
        timed_in_workers = isinstance(suite, ParallelTestSuite)
        result = TextTestRunner(
            # redgreen binds sys.stderr as a default argument at import: pass the current one,
            # so redirect_stderr (in this runner's own tests) captures the run's output too
            stream=sys.stderr,
            verbosity=self.verbosity,
            failfast=self.failfast,
            resultclass=DurationsTextTestResult if timed_in_workers else TimedTextTestResult,
        ).run(suite)
        if self.durations > 0:
            self.report_durations(result.durations, elapsed_seconds=monotonic() - start)
        return result

    def report_durations(self, durations, elapsed_seconds):
        sys.stderr.write(format_text_report(durations, self.durations, elapsed_seconds))
        github_step_summary = os.environ.get("GITHUB_STEP_SUMMARY")
        if github_step_summary:
            with open(github_step_summary, "a", encoding="utf-8") as summary:
                summary.write(format_markdown_report(durations, self.durations, elapsed_seconds))
