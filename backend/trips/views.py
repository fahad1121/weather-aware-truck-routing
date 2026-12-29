from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework import status
from .services.geocoding_service import (
    geocode_address,
    GeocodingError,
)
from datetime import datetime, timezone
from .services.routing_service import (
    get_route_options,
    RoutingError,
)
from .services.trip_analysis_service import analyze_trip
from .services.weather_service import WeatherError
import math


@api_view(["GET"])
def health_check(request):
    return Response({
        "status": "success",
        "message": "Weather-Aware Truck Routing API is running.",
        "version": "1.0.0",
    })


@api_view(["GET"])
def geocode_location(request):
    address = request.query_params.get("address", "").strip()

    if not address:
        return Response(
            {"error": "Address is required."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    try:
        location = geocode_address(address)
        return Response({
            "status": "success",
            "location": location,
        })
    except GeocodingError as exc:
        return Response(
            {"error": str(exc)},
            status=status.HTTP_502_BAD_GATEWAY,
        )


@api_view(["POST"])
def generate_routes(request):
    origin_address = str(request.data.get("origin", "")).strip()
    destination_address = str(
        request.data.get("destination", "")
    ).strip()

    if not origin_address or not destination_address:
        return Response(
            {"error": "Origin and destination are required."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    try:
        origin = geocode_address(origin_address)
        destination = geocode_address(destination_address)

        routes = get_route_options(origin, destination)

        return Response({
            "status": "success",
            "origin": origin,
            "destination": destination,
            "routes": routes,
            "route_count": len(routes),
        })

    except (GeocodingError, RoutingError) as exc:
        return Response(
            {"error": str(exc)},
            status=status.HTTP_502_BAD_GATEWAY,
        )


@api_view(["POST"])
def analyze_trip_view(request):
    origin_address = str(request.data.get("origin", "")).strip()
    destination_address = str(
        request.data.get("destination", "")
    ).strip()

    departure_value = request.data.get("departure_time")
    load_weight = request.data.get("load_weight_lbs")
    interval = request.data.get("checkpoint_interval_miles", 25)

    if not origin_address or not destination_address:
        return Response(
            {"error": "Origin and destination are required."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    try:
        load_weight = float(load_weight)
        interval = int(interval)

        if not math.isfinite(load_weight):
            raise ValueError("Load weight must be a finite number.")

        if load_weight <= 0:
            raise ValueError("Load weight must be greater than zero.")

        if interval not in {10, 25, 50}:
            raise ValueError("Checkpoint interval must be 10, 25, or 50.")

        if not departure_value:
            raise ValueError("Departure time is required.")

        departure_time = datetime.fromisoformat(
            str(departure_value).replace("Z", "+00:00")
        )

        if departure_time.tzinfo is None:
            raise ValueError("Departure time must include a timezone.")

        departure_time = departure_time.astimezone(timezone.utc)

    except (TypeError, ValueError) as exc:
        return Response(
            {"error": str(exc)},
            status=status.HTTP_400_BAD_REQUEST,
        )

    try:
        origin = geocode_address(origin_address)
        destination = geocode_address(destination_address)

        routes = get_route_options(origin, destination)

        result = analyze_trip(
            origin=origin,
            destination=destination,
            routes=routes,
            departure_time=departure_time,
            load_weight_lbs=load_weight,
            interval_miles=interval,
        )

        return Response({
            "status": "success",
            "data": result,
        })

    except (GeocodingError, RoutingError, WeatherError) as exc:
        return Response(
            {"error": str(exc)},
            status=status.HTTP_502_BAD_GATEWAY,
        )

