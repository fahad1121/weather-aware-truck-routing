
from unittest.mock import patch

from django.test import SimpleTestCase
from rest_framework.test import APIClient
from rest_framework import status
from trips.services.geocoding_service import GeocodingError
from trips.services.routing_service import RoutingError
from trips.services.weather_service import WeatherError

class TripAnalysisAPITests(SimpleTestCase):

    def setUp(self):
        self.client = APIClient()
        self.url = "/api/v1/trip-analysis/"

        self.valid_payload = {
            "origin": "Dallas, Texas, USA",
            "destination": "Houston, Texas, USA",
            "departure_time": "2026-12-28T12:00:00Z",
            "load_weight_lbs": 25000,
            "checkpoint_interval_miles": 25,
        }

    @patch("trips.views.analyze_trip")
    @patch("trips.views.get_route_options")
    @patch("trips.views.geocode_address")
    def test_trip_analysis_success(
        self,
        mock_geocode,
        mock_routes,
        mock_analyze,
    ):
        mock_geocode.side_effect = [
            {"name": "Dallas", "latitude": 32.77, "longitude": -96.79},
            {"name": "Houston", "latitude": 29.76, "longitude": -95.36},
        ]

        mock_routes.return_value = [{"name": "Route 1"}]

        mock_analyze.return_value = {
            "recommended_route": {"name": "Route 1"},
            "routes": [{"name": "Route 1"}],
        }

        response = self.client.post(
            self.url,
            self.valid_payload,
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], "success")
        self.assertIn("recommended_route", response.data["data"])

        mock_geocode.assert_called()
        mock_routes.assert_called_once()
        mock_analyze.assert_called_once()

    def test_missing_origin_returns_400(self):
        payload = self.valid_payload.copy()
        payload["origin"] = ""

        response = self.client.post(
            self.url,
            payload,
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_missing_destination_returns_400(self):
        payload = self.valid_payload.copy()
        payload["destination"] = ""

        response = self.client.post(
            self.url,
            payload,
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_missing_departure_time_returns_400(self):
        payload = self.valid_payload.copy()
        payload["departure_time"] = ""

        response = self.client.post(
            self.url,
            payload,
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_invalid_departure_time_returns_400(self):
        payload = self.valid_payload.copy()
        payload["departure_time"] = "invalid-date"

        response = self.client.post(
            self.url,
            payload,
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_timezone_is_required(self):
        payload = self.valid_payload.copy()
        payload["departure_time"] = "2026-12-28T12:00:00"

        response = self.client.post(
            self.url,
            payload,
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_zero_load_weight_returns_400(self):
        payload = self.valid_payload.copy()
        payload["load_weight_lbs"] = 0

        response = self.client.post(
            self.url,
            payload,
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_invalid_checkpoint_interval_returns_400(self):
        payload = self.valid_payload.copy()
        payload["checkpoint_interval_miles"] = 15

        response = self.client.post(
            self.url,
            payload,
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)


    def test_negative_load_weight_returns_400(self):
        payload = self.valid_payload.copy()
        payload["load_weight_lbs"] = -100

        response = self.client.post(self.url, payload, format="json")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_nan_load_weight_returns_400(self):
        payload = self.valid_payload.copy()
        payload["load_weight_lbs"] = "NaN"

        response = self.client.post(self.url, payload, format="json")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_infinite_load_weight_returns_400(self):
        payload = self.valid_payload.copy()
        payload["load_weight_lbs"] = "Infinity"

        response = self.client.post(self.url, payload, format="json")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_missing_load_weight_returns_400(self):
        payload = self.valid_payload.copy()
        payload.pop("load_weight_lbs")

        response = self.client.post(self.url, payload, format="json")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)


    @patch("trips.views.geocode_address")
    def test_geocoding_failure_returns_502(self, mock_geocode):
        mock_geocode.side_effect = GeocodingError("Geocoding provider failed.")

        response = self.client.post(
            self.url,
            self.valid_payload,
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_502_BAD_GATEWAY)

    @patch("trips.views.get_route_options")
    @patch("trips.views.geocode_address")
    def test_routing_failure_returns_502(
        self,
        mock_geocode,
        mock_routes,
    ):
        mock_geocode.side_effect = [
            {"name": "Dallas"},
            {"name": "Houston"},
        ]
        mock_routes.side_effect = RoutingError("Routing provider failed.")

        response = self.client.post(
            self.url,
            self.valid_payload,
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_502_BAD_GATEWAY)

    @patch("trips.views.analyze_trip")
    @patch("trips.views.get_route_options")
    @patch("trips.views.geocode_address")
    def test_weather_failure_returns_502(
        self,
        mock_geocode,
        mock_routes,
        mock_analyze,
    ):
        mock_geocode.side_effect = [
            {"name": "Dallas"},
            {"name": "Houston"},
        ]
        mock_routes.return_value = [{"name": "Route 1"}]
        mock_analyze.side_effect = WeatherError("Weather provider failed.")

        response = self.client.post(
            self.url,
            self.valid_payload,
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_502_BAD_GATEWAY)

