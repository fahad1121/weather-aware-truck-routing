import logging
from typing import Any

import httpx
from django.conf import settings


logger = logging.getLogger(__name__)

ROUTING_URL = (
    "https://api.heigit.org/openrouteservice/v2/"
    "directions/driving-hgv/geojson"
)


class RoutingError(Exception):
    """Raised when the routing provider cannot produce a usable route."""


def get_route(
    origin: dict,
    destination: dict,
    preference: str,
    options: dict | None = None,
    display_name: str | None = None,
) -> dict:
    """Request one heavy-goods-vehicle route from HeiGIT/openrouteservice."""
    if not settings.HEIGIT_API_KEY:
        raise RoutingError("HeiGIT API key is not configured.")

    payload: dict[str, Any] = {
        "coordinates": [
            [origin["longitude"], origin["latitude"]],
            [destination["longitude"], destination["latitude"]],
        ],
        "preference": preference,
        "units": "m",
        "instructions": False,
    }

    if options:
        payload["options"] = options

    try:
        response = httpx.post(
            ROUTING_URL,
            json=payload,
            headers={
                "Authorization": settings.HEIGIT_API_KEY,
                "Content-Type": "application/json",
            },
            timeout=45,
        )
        response.raise_for_status()
        data = response.json()
    except httpx.HTTPError as exc:
        raise RoutingError(f"Routing provider failed: {exc}") from exc
    except ValueError as exc:
        raise RoutingError("Routing provider returned invalid JSON.") from exc

    features = data.get("features", [])
    if not features:
        raise RoutingError("No route found.")

    feature = features[0]
    try:
        geometry = feature["geometry"]
        summary = feature["properties"]["summary"]
        distance_meters = float(summary["distance"])
        duration_seconds = float(summary["duration"])
    except (KeyError, TypeError, ValueError) as exc:
        raise RoutingError("Routing provider returned an incomplete route.") from exc

    if not isinstance(geometry, dict):
        raise RoutingError("Routing provider returned invalid route geometry.")

    coordinates = geometry.get("coordinates")
    if geometry.get("type") != "LineString" or not isinstance(coordinates, list) or len(coordinates) < 2:
        raise RoutingError("Routing provider returned invalid route geometry.")

    return {
        "name": display_name or preference.replace("-", " ").title(),
        "preference": preference,
        "distance_meters": distance_meters,
        "distance_miles": round(distance_meters / 1609.344, 2),
        "duration_seconds": duration_seconds,
        "duration_minutes": round(duration_seconds / 60),
        "geometry": geometry,
        "route_strategy": options or {"preference": preference},
    }


def _geometry_signature(route: dict) -> tuple:
    """Create a stable signature so identical provider paths are not shown twice."""
    coordinates = route.get("geometry", {}).get("coordinates", [])
    try:
        return tuple(
            (round(float(point[0]), 5), round(float(point[1]), 5))
            for point in coordinates
        )
    except (TypeError, ValueError, IndexError):
        return tuple()


def get_route_options(origin: dict, destination: dict) -> list:
    """Return up to three genuinely distinct HGV routes.

    First try the normal fastest/shortest/recommended preferences. If these
    produce duplicate paths, try additional driving-profile variants that
    avoid tollways and then highways. Never fabricate duplicate alternatives.
    """
    candidates = [
        {
            "preference": "fastest",
            "name": "Fastest",
            "options": None,
        },
        {
            "preference": "shortest",
            "name": "Shortest",
            "options": None,
        },
        {
            "preference": "recommended",
            "name": "Recommended",
            "options": None,
        },
        {
            "preference": "fastest",
            "name": "Avoid tollways",
            "options": {"avoid_features": ["tollways"]},
        },
        {
            "preference": "fastest",
            "name": "Avoid highways",
            "options": {"avoid_features": ["highways"]},
        },
    ]

    routes: list[dict] = []
    seen_geometries: set[tuple] = set()

    for candidate in candidates:
        if len(routes) >= 3:
            break

        try:
            route = get_route(
                origin=origin,
                destination=destination,
                preference=candidate["preference"],
                options=candidate["options"],
                display_name=candidate["name"],
            )
        except RoutingError as exc:
            logger.warning(
                "Route candidate '%s' failed: %s",
                candidate["name"],
                exc,
            )
            continue

        signature = _geometry_signature(route)
        if not signature:
            logger.warning("Route candidate '%s' had no usable geometry.", candidate["name"])
            continue

        if signature in seen_geometries:
            logger.info("Skipping duplicate route geometry: %s", candidate["name"])
            continue

        seen_geometries.add(signature)
        routes.append(route)

    if not routes:
        raise RoutingError("Unable to calculate any routes.")

    if len(routes) < 3:
        logger.warning(
            "Routing provider returned only %d distinct route(s); not creating duplicates.",
            len(routes),
        )

    return routes
