
RISK_LEVELS = {
    "Low": 1,
    "Moderate": 2,
    "High": 3,
    "Severe": 4,
    "No Travel": 5,
}


def classify_wind(wind_mph: float | None) -> str:
    if wind_mph is None:
        return "Unknown"

    if wind_mph >= 55:
        return "No Travel"
    if wind_mph >= 45:
        return "Severe"
    if wind_mph >= 35:
        return "High"
    if wind_mph >= 25:
        return "Moderate"

    return "Low"


def classify_rain(rain_inches: float | None) -> str:
    if rain_inches is None:
        return "Unknown"

    if rain_inches > 1.00:
        return "No Travel"
    if rain_inches >= 0.50:
        return "Severe"
    if rain_inches >= 0.25:
        return "High"
    if rain_inches >= 0.10:
        return "Moderate"

    return "Low"


def classify_snow(snow_inches: float | None) -> str:
    if snow_inches is None:
        return "Unknown"

    if snow_inches > 3.00:
        return "No Travel"
    if snow_inches >= 2.00:
        return "Severe"
    if snow_inches >= 1.00:
        return "High"
    if snow_inches >= 0.50:
        return "Moderate"

    return "Low"


def calculate_checkpoint_risk(
    weather: dict,
    load_weight_lbs: float,
) -> dict:
    """
    Calculate overall weather risk using weather conditions
    and truck load weight.

    Snowfall input is expected in inches per hour.
    """

    wind = weather.get("wind_speed_mph")
    rain = weather.get("rain_in")
    snow = weather.get("snowfall_in")

    wind_risk = classify_wind(wind)
    rain_risk = classify_rain(rain)
    snow_risk = classify_snow(snow)

    known_risks = [
        risk
        for risk in [wind_risk, rain_risk, snow_risk]
        if risk != "Unknown"
    ]

    if not known_risks:
        overall_risk = "Unknown"
    else:
        overall_risk = max(
            known_risks,
            key=lambda risk: RISK_LEVELS[risk],
        )

    # Assessment-specific truck load rules.
    if wind is not None:
        if wind >= 55:
            overall_risk = "No Travel"

        elif wind >= 45 and load_weight_lbs > 30000:
            overall_risk = "No Travel"

        elif wind >= 35 and load_weight_lbs > 40000:
            if RISK_LEVELS.get(overall_risk, 0) < RISK_LEVELS["Severe"]:
                overall_risk = "Severe"

    return {
        "overall_risk": overall_risk,
        "conditions": {
            "wind": wind_risk,
            "rain": rain_risk,
            "snow": snow_risk,
        },
    }
