
import httpx

WEATHER_API_URL = "https://api.open-meteo.com/v1/forecast"


class WeatherError(Exception):
    pass


def get_weather_forecast(
    latitude: float,
    longitude: float,
    forecast_days: int = 3,
) -> dict:
    """
    Retrieve hourly weather forecast for a checkpoint.
    """

    params = {
        "latitude": latitude,
        "longitude": longitude,
        "hourly": (
            "temperature_2m,"
            "precipitation,"
            "rain,"
            "snowfall,"
            "wind_speed_10m"
        ),
        "wind_speed_unit": "mph",
        "precipitation_unit": "inch",
        "forecast_days": forecast_days,
        "timezone": "UTC",
    }

    try:
        response = httpx.get(
            WEATHER_API_URL,
            params=params,
            timeout=30,
        )
        response.raise_for_status()
        data = response.json()

    except httpx.HTTPError as exc:
        raise WeatherError(
            "Weather provider request failed."
        ) from exc

    hourly = data.get("hourly")

    if not hourly or not hourly.get("time"):
        raise WeatherError("No hourly forecast data available.")

    return {
        "latitude": latitude,
        "longitude": longitude,
        "hourly": hourly,
    }

def get_weather_at_time(
    forecast: dict,
    estimated_arrival: str,
) -> dict:
    """
    Select the hourly forecast closest to checkpoint arrival.
    """

    from datetime import datetime, timezone

    arrival = datetime.fromisoformat(
        estimated_arrival.replace("Z", "+00:00")
    )

    if arrival.tzinfo is None:
        arrival = arrival.replace(tzinfo=timezone.utc)

    arrival = arrival.astimezone(timezone.utc)

    hourly = forecast["hourly"]
    forecast_times = hourly["time"]

    closest_index = min(
        range(len(forecast_times)),
        key=lambda index: abs(
            (
                datetime.fromisoformat(
                    forecast_times[index]
                ).replace(tzinfo=timezone.utc)
                - arrival
            ).total_seconds()
        ),
    )

    def value(key):
        values = hourly.get(key, [])
        return values[closest_index] if closest_index < len(values) else None


    snowfall_cm = value("snowfall")

    snowfall_inches = (
        snowfall_cm / 2.54
        if snowfall_cm is not None
        else None
    )

    return {
        "forecast_time": forecast_times[closest_index],
        "temperature_c": value("temperature_2m"),
        "wind_speed_mph": value("wind_speed_10m"),
        "precipitation_in": value("precipitation"),
        "rain_in": value("rain"),
        "snowfall_cm": snowfall_cm,
        "snowfall_in": snowfall_inches,
    }

