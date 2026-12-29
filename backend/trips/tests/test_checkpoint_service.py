
from datetime import datetime, timezone

from django.test import SimpleTestCase

from trips.services.checkpoint_service import (
    generate_checkpoints,
)


class CheckpointServiceTests(SimpleTestCase):

    def setUp(self):
        self.route = {
            "duration_seconds": 3600,
            "geometry": {
                "type": "LineString",
                "coordinates": [
                    [-96.80, 32.80],
                    [-96.70, 32.80],
                    [-96.60, 32.80],
                ],
            },
        }

        self.departure_time = datetime(
            2026, 12, 27, 12, 0,
            tzinfo=timezone.utc,
        )

    def test_generates_checkpoints(self):
        checkpoints = generate_checkpoints(
            self.route,
            self.departure_time,
            interval_miles=10,
        )

        self.assertGreater(len(checkpoints), 2)

        self.assertEqual(
            checkpoints[0]["distance_from_origin_miles"],
            0.0,
        )

        self.assertGreater(
            checkpoints[-1]["distance_from_origin_miles"],
            10,
        )

    def test_rejects_invalid_interval(self):
        with self.assertRaises(ValueError):
            generate_checkpoints(
                self.route,
                self.departure_time,
                interval_miles=15,
            )

    def test_arrival_times_increase(self):
        checkpoints = generate_checkpoints(
            self.route,
            self.departure_time,
            interval_miles=10,
        )

        arrival_times = [
            checkpoint["estimated_arrival"]
            for checkpoint in checkpoints
        ]

        self.assertEqual(
            arrival_times,
            sorted(arrival_times),
        )
