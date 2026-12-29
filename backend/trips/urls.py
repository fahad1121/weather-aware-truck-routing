from django.urls import path

from .views import (
    health_check,
    geocode_location,
    generate_routes,
    analyze_trip_view,
)

urlpatterns = [
    path("health/", health_check, name="health-check"),
    path("geocode/", geocode_location, name="geocode-location"),
    path("routes/", generate_routes, name="generate-routes"),
    path("trip-analysis/", analyze_trip_view, name="trip-analysis"),
]
