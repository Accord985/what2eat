from datetime import datetime, timezone
import unittest
from unittest.mock import patch

from recipe_probe import BEIJING, next_submission, wait_for_off_peak


class TimingTest(unittest.TestCase):
    def test_weekday_boundaries_and_weekend(self):
        for hour, minute, end in [(8, 59, None), (9, 0, 12), (11, 59, 12),
                                  (12, 0, None), (13, 59, None), (14, 0, 18),
                                  (17, 59, 18), (18, 0, None)]:
            now = datetime(2026, 12, 25, hour, minute, tzinfo=BEIJING)
            expected = now.replace(hour=end, minute=0) if end else now
            self.assertEqual(next_submission(now.astimezone(timezone.utc)), expected)
            weekend = now.replace(day=26)
            self.assertEqual(next_submission(weekend), weekend)

    @patch("recipe_probe.time.sleep")
    @patch("recipe_probe.datetime")
    def test_recheck_after_sleep(self, clock, sleep):
        day = datetime(2026, 12, 25, tzinfo=BEIJING)
        clock.now.side_effect = [day.replace(hour=h) for h in (11, 15, 18)]
        wait_for_off_peak()
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [3600, 10800])
