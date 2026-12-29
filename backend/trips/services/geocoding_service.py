import httpx

from django.conf import settings


PHOTON_URL = "https://api.heigit.org/photon/v1/api"


class GeocodingError(Exception):
    pass


def geocode_address(address: str) -> dict:
    if not settings.HEIGIT_API_KEY:
        raise GeocodingError("HeiGIT API key is not configured.")

    try:
        response = httpx.get(
            PHOTON_URL,
            params={
                "q": address,
                "limit": 1,
            },
            headers={
                "Authorization": settings.HEIGIT_API_KEY,
            },
            timeout=20,
        )

        response.raise_for_status()

        data = response.json()

    except httpx.HTTPError as exc:
        raise GeocodingError(
            "Geocoding provider request failed."
        ) from exc

    features = data.get("features", [])

    if not features:
        raise GeocodingError(
            f"No location found for '{address}'."
        )

    feature = features[0]

    longitude, latitude = feature["geometry"]["coordinates"]

    properties = feature.get("properties", {})

    return {
        "query": address,
        "name": properties.get("name", address),
        "city": properties.get("city"),
        "state": properties.get("state"),
        "country": properties.get("country"),
        "latitude": latitude,
        "longitude": longitude,
    }