
import math
from datetime import datetime, timedelta, timezone


EARTH_RADIUS_MILES = 3958.7613

ALLOWED_INTERVALS = {10, 25, 50}



def haversine_miles(point_a: list, point_b: list) -> float:
    """
    Calculate distance between two [longitude, latitude] points.
    """
    lon1, lat1 = point_a
    lon2, lat2 = point_b

    lat1 = math.radians(lat1)
    lat2 = math.radians(lat2)

    delta_lat = lat2 - lat1
    delta_lon = math.radians(lon2 - lon1)

    a = (
        math.sin(delta_lat / 2) ** 2
        + math.cos(lat1)
        * math.cos(lat2)
        * math.sin(delta_lon / 2) ** 2
    )

    return 2 * EARTH_RADIUS_MILES * math.asin(
        math.sqrt(a)
    )



def interpolate_point(
    point_a: list,
    point_b: list,
    fraction: float,
) -> list:
    """
    Interpolate between two [longitude, latitude] points.
    """
    longitude = point_a[0] + (
        point_b[0] - point_a[0]
    ) * fraction

    latitude = point_a[1] + (
        point_b[1] - point_a[1]
    ) * fraction

    return [longitude, latitude]


def build_checkpoint_distances(
    total_distance_miles: float,
    interval_miles: int,
) -> list:
    """
    Generate checkpoint distances, including route start
    and destination.
    """
    distances = [0.0]

    current_distance = float(interval_miles)

    while current_distance < total_distance_miles:
        distances.append(current_distance)
        current_distance += interval_miles

    if total_distance_miles > 0:
        distances.append(total_distance_miles)

    return distances


def generate_checkpoints(
    route: dict,
    departure_time: datetime,
    interval_miles: int = 25,
) -> list:
    """
    Generate checkpoints along a GeoJSON route.

    ETA is estimated proportionally using total route duration.
    """

    if interval_miles not in ALLOWED_INTERVALS:
        raise ValueError(
            "Interval must be 10, 25, or 50 miles."
        )

    if departure_time.tzinfo is None or departure_time.utcoffset() is None:
        raise ValueError(
            "Departure time must include timezone information."
        )

    geometry = route.get("geometry", {})
    coordinates = geometry.get("coordinates", [])

    if geometry.get("type") != "LineString" or len(coordinates) < 2:
        raise ValueError("Invalid route geometry.")

    duration_seconds = route.get("duration_seconds")

    if duration_seconds is None or duration_seconds < 0:
        raise ValueError("Invalid route duration.")

    # Calculate cumulative distance along the route geometry.
    cumulative_distances = [0.0]

    for index in range(1, len(coordinates)):
        segment_distance = haversine_miles(
            coordinates[index - 1],
            coordinates[index],
        )

        cumulative_distances.append(
            cumulative_distances[-1] + segment_distance
        )

    geometry_distance = cumulative_distances[-1]

    if geometry_distance <= 0:
        raise ValueError("Route geometry has zero distance.")

    checkpoint_distances = build_checkpoint_distances(
        geometry_distance,
        interval_miles,
    )

    checkpoints = []
    segment_index = 0

    for sequence, target_distance in enumerate(
        checkpoint_distances,
        start=1,
    ):
        while (
            segment_index < len(cumulative_distances) - 2
            and cumulative_distances[segment_index + 1] < target_distance
        ):
            segment_index += 1

        start_distance = cumulative_distances[segment_index]
        end_distance = cumulative_distances[segment_index + 1]

        segment_length = end_distance - start_distance

        if segment_length == 0:
            fraction = 0.0
        else:
            fraction = (
                target_distance - start_distance
            ) / segment_length

        point = interpolate_point(
            coordinates[segment_index],
            coordinates[segment_index + 1],
            fraction,
        )

        progress = target_distance / geometry_distance

        estimated_seconds = duration_seconds * progress

        estimated_arrival = (
            departure_time
            + timedelta(seconds=estimated_seconds)
        )

        checkpoints.append({
            "sequence": sequence,
            "distance_from_origin_miles": round(
                target_distance, 2
            ),
            "longitude": round(point[0], 6),
            "latitude": round(point[1], 6),
            "estimated_arrival": estimated_arrival.isoformat(),
        })

    return checkpoints
