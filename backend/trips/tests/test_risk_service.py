from django.test import SimpleTestCase

from trips.services.risk_service import (
    calculate_checkpoint_risk,
    classify_wind,
    classify_rain,
    classify_snow,
)


class RiskServiceTests(SimpleTestCase):

    def test_wind_classification(self):
        self.assertEqual(classify_wind(20), "Low")
        self.assertEqual(classify_wind(25), "Moderate")
        self.assertEqual(classify_wind(35), "High")
        self.assertEqual(classify_wind(45), "Severe")
        self.assertEqual(classify_wind(55), "No Travel")

    def test_rain_classification(self):
        self.assertEqual(classify_rain(0.05), "Low")
        self.assertEqual(classify_rain(0.10), "Moderate")
        self.assertEqual(classify_rain(0.25), "High")
        self.assertEqual(classify_rain(0.50), "Severe")
        self.assertEqual(classify_rain(1.01), "No Travel")

    def test_snow_classification(self):
        self.assertEqual(classify_snow(0.2), "Low")
        self.assertEqual(classify_snow(0.5), "Moderate")
        self.assertEqual(classify_snow(1.0), "High")
        self.assertEqual(classify_snow(2.0), "Severe")
        self.assertEqual(classify_snow(3.1), "No Travel")

    def test_load_weight_rule(self):
        weather = {
            "wind_speed_mph": 46,
            "rain_in": 0,
            "snowfall_in": 0,
        }

        result = calculate_checkpoint_risk(
            weather,
            load_weight_lbs=35000,
        )

        self.assertEqual(
            result["overall_risk"],
            "No Travel",
        )

    def test_heavy_load_severe_rule(self):
        weather = {
            "wind_speed_mph": 36,
            "rain_in": 0,
            "snowfall_in": 0,
        }

        result = calculate_checkpoint_risk(
            weather,
            load_weight_lbs=45000,
        )

        self.assertEqual(
            result["overall_risk"],
            "Severe",
        )

    def test_wind_boundary_values(self):
        self.assertEqual(classify_wind(34.9), "Moderate")
        self.assertEqual(classify_wind(44.9), "High")
        self.assertEqual(classify_wind(54.9), "Severe")
        self.assertEqual(classify_wind(None), "Unknown")

    def test_rain_boundary_values(self):
        self.assertEqual(classify_rain(0.249), "Moderate")
        self.assertEqual(classify_rain(0.499), "High")
        self.assertEqual(classify_rain(1.00), "Severe")
        self.assertEqual(classify_rain(None), "Unknown")

    def test_snow_boundary_values(self):
        self.assertEqual(classify_snow(0.49), "Low")
        self.assertEqual(classify_snow(0.99), "Moderate")
        self.assertEqual(classify_snow(1.99), "High")
        self.assertEqual(classify_snow(3.00), "Severe")
        self.assertEqual(classify_snow(None), "Unknown")

    def test_exact_load_weight_boundaries(self):
        weather_45 = {
            "wind_speed_mph": 45,
            "rain_in": 0,
            "snowfall_in": 0,
        }
        weather_35 = {
            "wind_speed_mph": 35,
            "rain_in": 0,
            "snowfall_in": 0,
        }

        result_30000 = calculate_checkpoint_risk(
            weather_45, 30000
        )
        result_40000 = calculate_checkpoint_risk(
            weather_35, 40000
        )

        self.assertEqual(result_30000["overall_risk"], "Severe")
        self.assertEqual(result_40000["overall_risk"], "High")

    def test_55_mph_no_travel_for_light_load(self):
        weather = {
            "wind_speed_mph": 55,
            "rain_in": 0,
            "snowfall_in": 0,
        }

        result = calculate_checkpoint_risk(weather, 10000)

        self.assertEqual(result["overall_risk"], "No Travel")

    def test_highest_weather_condition_determines_risk(self):
        weather = {
            "wind_speed_mph": 10,
            "rain_in": 0.50,
            "snowfall_in": 0,
        }

        result = calculate_checkpoint_risk(weather, 20000)

        self.assertEqual(result["overall_risk"], "Severe")
