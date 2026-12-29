
from datetime import datetime, timezone
from unittest.mock import patch

from django.test import SimpleTestCase

from trips.services.trip_analysis_service import analyze_route


class AnalyzeRouteTests(SimpleTestCase):

    def setUp(self):
        self.departure_time = datetime(
            2026, 12, 28, 12, 0, tzinfo=timezone.utc
        )

        self.route = {
            "name": "Test Route",
            "duration_seconds": 3600,
            "distance_miles": 20,
        }

        self.checkpoints = [
            {
                "sequence": 1,
                "distance_from_origin_miles": 0.0,
                "longitude": -96.8,
                "latitude": 32.7,
                "estimated_arrival": "2026-12-28T12:00:00+00:00",
            },
            {
                "sequence": 2,
                "distance_from_origin_miles": 10.0,
                "longitude": -96.7,
                "latitude": 32.8,
                "estimated_arrival": "2026-12-28T12:30:00+00:00",
            },
            {
                "sequence": 3,
                "distance_from_origin_miles": 20.0,
                "longitude": -96.6,
                "latitude": 32.9,
                "estimated_arrival": "2026-12-28T13:00:00+00:00",
            },
        ]

    @patch("trips.services.trip_analysis_service.get_weather_at_time")
    @patch("trips.services.trip_analysis_service.get_weather_forecast")
    @patch("trips.services.trip_analysis_service.generate_checkpoints")
    def test_analyze_route_calculates_risk_miles(
        self,
        mock_checkpoints,
        mock_forecast,
        mock_weather_at_time,
    ):
        mock_checkpoints.return_value = self.checkpoints

        mock_forecast.return_value = {
            "hourly": {"time": []}
        }

        mock_weather_at_time.side_effect = [
            {
                "wind_speed_mph": 10,
                "rain_in": 0.0,
                "snowfall_in": 0.0,
            },
            {
                "wind_speed_mph": 40,
                "rain_in": 0.0,
                "snowfall_in": 0.0,
            },
        ]

        result = analyze_route(
            route=self.route,
            departure_time=self.departure_time,
            load_weight_lbs=20000,
            interval_miles=10,
        )

        self.assertEqual(result["risk_summary"]["Low"], 10.0)
        self.assertEqual(result["risk_summary"]["High"], 10.0)
        self.assertEqual(result["risk_summary"]["Moderate"], 0.0)
        self.assertEqual(result["analyzed_miles"], 20.0)

    @patch("trips.services.trip_analysis_service.get_weather_at_time")
    @patch("trips.services.trip_analysis_service.get_weather_forecast")
    @patch("trips.services.trip_analysis_service.generate_checkpoints")
    def test_average_risk_score_is_weighted_by_segment_distance(
        self,
        mock_checkpoints,
        mock_forecast,
        mock_weather_at_time,
    ):
        mock_checkpoints.return_value = self.checkpoints
        mock_forecast.return_value = {"hourly": {"time": []}}

        mock_weather_at_time.side_effect = [
            {
                "wind_speed_mph": 10,
                "rain_in": 0.0,
                "snowfall_in": 0.0,
            },
            {
                "wind_speed_mph": 40,
                "rain_in": 0.0,
                "snowfall_in": 0.0,
            },
        ]

        result = analyze_route(
            route=self.route,
            departure_time=self.departure_time,
            load_weight_lbs=20000,
            interval_miles=10,
        )

        # Low = 1, High = 3.
        # (1 * 10 + 3 * 10) / 20 = 2.
        self.assertEqual(result["average_risk_score"], 2.0)

    @patch("trips.services.trip_analysis_service.get_weather_at_time")
    @patch("trips.services.trip_analysis_service.get_weather_forecast")
    @patch("trips.services.trip_analysis_service.generate_checkpoints")
    def test_destination_checkpoint_is_not_weather_analyzed(
        self,
        mock_checkpoints,
        mock_forecast,
        mock_weather_at_time,
    ):
        mock_checkpoints.return_value = self.checkpoints
        mock_forecast.return_value = {"hourly": {"time": []}}

        mock_weather_at_time.return_value = {
            "wind_speed_mph": 10,
            "rain_in": 0.0,
            "snowfall_in": 0.0,
        }

        result = analyze_route(
            route=self.route,
            departure_time=self.departure_time,
            load_weight_lbs=20000,
            interval_miles=10,
        )

        self.assertEqual(len(result["checkpoints"]), 2)
        self.assertEqual(mock_forecast.call_count, 2)
        self.assertEqual(mock_weather_at_time.call_count, 2)

    @patch("trips.services.trip_analysis_service.get_weather_at_time")
    @patch("trips.services.trip_analysis_service.get_weather_forecast")
    @patch("trips.services.trip_analysis_service.generate_checkpoints")
    def test_load_weight_rules_are_applied(
        self,
        mock_checkpoints,
        mock_forecast,
        mock_weather_at_time,
    ):
        mock_checkpoints.return_value = self.checkpoints
        mock_forecast.return_value = {"hourly": {"time": []}}

        mock_weather_at_time.side_effect = [
            {
                "wind_speed_mph": 46,
                "rain_in": 0.0,
                "snowfall_in": 0.0,
            },
            {
                "wind_speed_mph": 10,
                "rain_in": 0.0,
                "snowfall_in": 0.0,
            },
        ]

        result = analyze_route(
            route=self.route,
            departure_time=self.departure_time,
            load_weight_lbs=35000,
            interval_miles=10,
        )

        self.assertEqual(result["risk_summary"]["No Travel"], 10.0)
        self.assertEqual(result["risk_summary"]["Low"], 10.0)
