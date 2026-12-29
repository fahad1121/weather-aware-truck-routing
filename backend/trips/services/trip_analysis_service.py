from datetime import datetime, timedelta, timezone

from .checkpoint_service import generate_checkpoints
from .weather_service import (
    get_weather_forecast,
    get_weather_at_time,
    WeatherError,
)
from .risk_service import calculate_checkpoint_risk, RISK_LEVELS


FORECAST_HORIZON_HOURS = 48
MAX_FORECAST_MATCH_MINUTES = 90


def _parse_utc_datetime(value: str) -> datetime:
    """Parse an ISO timestamp and normalize it to UTC."""
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _hourly_weather_at_index(hourly: dict, index: int) -> dict:
    """Convert one Open-Meteo hourly row into the application's weather schema."""
    times = hourly.get("time", [])

    def value(key):
        values = hourly.get(key) or []
        return values[index] if index < len(values) else None

    snowfall_cm = value("snowfall")
    snowfall_inches = snowfall_cm / 2.54 if snowfall_cm is not None else None

    return {
        "forecast_time": times[index],
        "temperature_c": value("temperature_2m"),
        "wind_speed_mph": value("wind_speed_10m"),
        "precipitation_in": value("precipitation"),
        "rain_in": value("rain"),
        "snowfall_cm": snowfall_cm,
        "snowfall_in": snowfall_inches,
    }


def _build_hourly_checkpoint_forecast(
    forecast: dict,
    estimated_arrival: str,
    load_weight_lbs: float,
) -> list:
    """Build forecast/risk snapshots from checkpoint arrival through +48 hours.

    The offset is relative to this checkpoint's planned arrival, not the trip's
    departure. Missing/out-of-window forecast values are marked Unknown rather
    than reusing stale weather data.
    """
    hourly = forecast.get("hourly") or {}
    times = hourly.get("time") or []
    if not times:
        return []

    parsed_times = [_parse_utc_datetime(value) for value in times]
    arrival = _parse_utc_datetime(estimated_arrival)
    max_difference = MAX_FORECAST_MATCH_MINUTES * 60
    series = []

    for offset in range(FORECAST_HORIZON_HOURS + 1):
        target = arrival + timedelta(hours=offset)
        closest_index = min(
            range(len(parsed_times)),
            key=lambda index: abs((parsed_times[index] - target).total_seconds()),
        )
        difference = abs((parsed_times[closest_index] - target).total_seconds())

        if difference > max_difference:
            series.append({
                "offset_hours": offset,
                "forecast_time": None,
                "weather": None,
                "risk": {
                    "overall_risk": "Unknown",
                    "conditions": {
                        "wind": "Unknown",
                        "rain": "Unknown",
                        "snow": "Unknown",
                    },
                },
            })
            continue

        weather = _hourly_weather_at_index(hourly, closest_index)
        risk = calculate_checkpoint_risk(
            weather=weather,
            load_weight_lbs=load_weight_lbs,
        )
        series.append({
            "offset_hours": offset,
            "forecast_time": weather["forecast_time"],
            "weather": weather,
            "risk": risk,
        })

    return series


def analyze_route(
    route: dict,
    departure_time: datetime,
    load_weight_lbs: float,
    interval_miles: int,
) -> dict:
    """Analyze one route using weather at each checkpoint.

    Each checkpoint's weather represents the road segment from that checkpoint
    to the next checkpoint. In addition to arrival-time conditions, return an
    hourly 0–48-hour forecast series for the interactive corridor heatmap.
    """
    checkpoints = generate_checkpoints(
        route=route,
        departure_time=departure_time,
        interval_miles=interval_miles,
    )

    analyzed_checkpoints = []
    risk_miles = {
        "Low": 0.0,
        "Moderate": 0.0,
        "High": 0.0,
        "Severe": 0.0,
        "No Travel": 0.0,
        "Unknown": 0.0,
    }

    weighted_risk_total = 0.0
    total_analyzed_miles = 0.0

    # The final checkpoint is the destination and has no following road segment.
    for index in range(len(checkpoints) - 1):
        checkpoint = checkpoints[index]
        next_checkpoint = checkpoints[index + 1]

        segment_miles = (
            next_checkpoint["distance_from_origin_miles"]
            - checkpoint["distance_from_origin_miles"]
        )

        forecast = get_weather_forecast(
            latitude=checkpoint["latitude"],
            longitude=checkpoint["longitude"],
        )

        weather = get_weather_at_time(
            forecast,
            checkpoint["estimated_arrival"],
        )

        risk_result = calculate_checkpoint_risk(
            weather=weather,
            load_weight_lbs=load_weight_lbs,
        )

        risk = risk_result["overall_risk"]
        risk_miles[risk] += segment_miles

        if risk != "Unknown":
            weighted_risk_total += RISK_LEVELS[risk] * segment_miles
            total_analyzed_miles += segment_miles

        hourly_forecast = _build_hourly_checkpoint_forecast(
            forecast=forecast,
            estimated_arrival=checkpoint["estimated_arrival"],
            load_weight_lbs=load_weight_lbs,
        )

        analyzed_checkpoints.append({
            **checkpoint,
            "segment_miles": round(segment_miles, 2),
            "weather": weather,
            "risk": risk_result,
            "hourly_forecast": hourly_forecast,
        })

    average_risk = (
        round(weighted_risk_total / total_analyzed_miles, 2)
        if total_analyzed_miles > 0
        else None
    )

    return {
        **route,
        "checkpoints": analyzed_checkpoints,
        "risk_summary": {
            key: round(value, 2)
            for key, value in risk_miles.items()
        },
        "average_risk_score": average_risk,
        "analyzed_miles": round(total_analyzed_miles, 2),
    }


def recommend_route(routes: list) -> list:
    """Rank routes using the assessment's recommendation priorities.

    No Travel miles are counted as Severe-or-worse miles.
    """
    def score(route):
        risks = route["risk_summary"]
        severe_or_worse_miles = risks["Severe"] + risks["No Travel"]

        return (
            severe_or_worse_miles,
            risks["High"],
            (
                route["average_risk_score"]
                if route["average_risk_score"] is not None
                else float("inf")
            ),
            route["duration_seconds"],
        )

    return sorted(routes, key=score)


def analyze_trip(
    origin: dict,
    destination: dict,
    routes: list,
    departure_time: datetime,
    load_weight_lbs: float,
    interval_miles: int,
) -> dict:
    analyzed_routes = []

    for route in routes:
        analyzed_routes.append(
            analyze_route(
                route=route,
                departure_time=departure_time,
                load_weight_lbs=load_weight_lbs,
                interval_miles=interval_miles,
            )
        )

    ranked_routes = recommend_route(analyzed_routes)

    for index, route in enumerate(ranked_routes, start=1):
        route["recommendation_rank"] = index
        route["is_recommended"] = index == 1

    return {
        "origin": origin,
        "destination": destination,
        "departure_time": departure_time.isoformat(),
        "load_weight_lbs": load_weight_lbs,
        "checkpoint_interval_miles": interval_miles,
        "recommended_route": ranked_routes[0],
        "routes": ranked_routes,
    }

