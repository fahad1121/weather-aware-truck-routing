from unittest.mock import patch

from django.test import SimpleTestCase

from trips.services.routing_service import get_route_options


class GetRouteOptionsTests(SimpleTestCase):
    def setUp(self):
        self.origin = {"longitude": -96.8, "latitude": 32.7}
        self.destination = {"longitude": -95.4, "latitude": 29.8}

    def make_route(self, name, coordinates):
        return {
            "name": name,
            "preference": "fastest",
            "distance_meters": 100000,
            "distance_miles": 62.14,
            "duration_seconds": 3600,
            "duration_minutes": 60,
            "geometry": {
                "type": "LineString",
                "coordinates": coordinates,
            },
        }

    @patch("trips.services.routing_service.get_route")
    def test_returns_three_unique_routes_using_fallback_when_needed(self, mock_get_route):
        route_a = self.make_route("Fastest", [[-96.8, 32.7], [-95.4, 29.8]])
        route_b = self.make_route("Shortest", [[-96.8, 32.7], [-96.0, 31.5], [-95.4, 29.8]])
        route_c = self.make_route("Avoid tollways", [[-96.8, 32.7], [-95.9, 31.2], [-95.4, 29.8]])

        mock_get_route.side_effect = [
            route_a,
            route_b,
            self.make_route("Recommended", [[-96.8, 32.7], [-95.4, 29.8]]),
            route_c,
        ]

        routes = get_route_options(self.origin, self.destination)

        self.assertEqual(len(routes), 3)
        self.assertEqual([route["name"] for route in routes], ["Fastest", "Shortest", "Avoid tollways"])
        self.assertEqual(mock_get_route.call_count, 4)
        self.assertEqual(
            mock_get_route.call_args_list[3].kwargs["options"],
            {"avoid_features": ["tollways"]},
        )

    @patch("trips.services.routing_service.get_route")
    def test_does_not_return_duplicate_routes_if_no_unique_fallback_exists(self, mock_get_route):
        same_route = self.make_route("Same", [[-96.8, 32.7], [-95.4, 29.8]])
        mock_get_route.return_value = same_route

        routes = get_route_options(self.origin, self.destination)

        self.assertEqual(len(routes), 1)
        self.assertEqual(mock_get_route.call_count, 5)

    @patch("trips.services.routing_service.get_route")
    def test_raises_when_no_route_candidate_succeeds(self, mock_get_route):
        from trips.services.routing_service import RoutingError

        mock_get_route.side_effect = RoutingError("provider unavailable")

        with self.assertRaises(RoutingError):
            get_route_options(self.origin, self.destination)

        self.assertEqual(mock_get_route.call_count, 5)
