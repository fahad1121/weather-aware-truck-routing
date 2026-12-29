import { useEffect, useRef, useState } from "react";
import * as maplibregl from "maplibre-gl";
import type { Map as MapLibreMap, MapLayerMouseEvent } from "maplibre-gl";
import mapLibreWorkerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";
import api from "./services/api";
import "./App.css";
import "./WeatherForecast.css";
import "maplibre-gl/dist/maplibre-gl.css";

// MapLibre GL JS v6 needs an explicit worker URL when bundled with Vite.
// Configure it before creating the first map instance.
maplibregl.setWorkerUrl(mapLibreWorkerUrl);

declare global {
  interface Window {
    __spotterMap?: MapLibreMap;
  }
}

type RiskSummary = {
  Low: number;
  Moderate: number;
  High: number;
  Severe: number;
  "No Travel": number;
  Unknown: number;
};

type RouteOption = {
  name?: string;
  preference?: string;
  distance_miles?: number;
  duration_seconds?: number;
  geometry?: {
    type?: string;
    coordinates?: [number, number][];
  };
  risk_summary?: RiskSummary;
  checkpoints?: RouteCheckpoint[];
  average_risk_score?: number | null;
  recommendation_rank?: number;
  is_recommended?: boolean;
};

type CheckpointWeather = {
  forecast_time?: string;
  temperature_c?: number | null;
  wind_speed_mph?: number | null;
  precipitation_in?: number | null;
  rain_in?: number | null;
  snowfall_cm?: number | null;
  snowfall_in?: number | null;
};

type CheckpointRisk = {
  overall_risk?: string;
  conditions?: {
    wind?: string;
    rain?: string;
    snow?: string;
  };
};

type CheckpointForecast = {
  offset_hours: number;
  forecast_time?: string | null;
  weather?: CheckpointWeather | null;
  risk?: CheckpointRisk;
};

type RouteCheckpoint = {
  sequence: number;
  distance_from_origin_miles: number;
  longitude: number;
  latitude: number;
  estimated_arrival: string;
  segment_miles?: number;
  weather?: CheckpointWeather;
  risk?: CheckpointRisk;
  hourly_forecast?: CheckpointForecast[];
};

type AnalysisResponse = {
  status: string;
  data: {
    origin: { name?: string };
    destination: { name?: string };
    recommended_route: RouteOption;
    routes: RouteOption[];
  };
};

const emptyRisk: RiskSummary = {
  Low: 0,
  Moderate: 0,
  High: 0,
  Severe: 0,
  "No Travel": 0,
  Unknown: 0,
};

function formatDuration(seconds = 0) {
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.round((seconds % 3600) / 60);
  return `${hours}h ${minutes}m`;
}

function formatDistance(miles = 0) {
  return `${miles.toFixed(1)} mi`;
}

function getRouteName(route: RouteOption, index: number) {
  return route.name || route.preference || `Route ${index + 1}`;
}


const RISK_COLORS: Record<string, string> = {
  Low: "#269e6a",
  Moderate: "#dca62e",
  High: "#e77a31",
  Severe: "#d74646",
  "No Travel": "#7f1d3d",
  Unknown: "#87938c",
};

const RISK_SCORES: Record<string, number> = {
  Low: 1,
  Moderate: 2,
  High: 3,
  Severe: 4,
  "No Travel": 5,
};

function getCheckpointForecast(
    checkpoint: RouteCheckpoint,
    forecastHour: number,
): CheckpointForecast {
  const forecast = checkpoint.hourly_forecast?.find(
      (item) => item.offset_hours === forecastHour,
  );

  if (forecast && !(forecastHour === 0 && !forecast.weather && checkpoint.weather)) {
    return forecast;
  }

  if (forecastHour === 0 && checkpoint.weather) {
    return {
      offset_hours: 0,
      forecast_time: checkpoint.weather.forecast_time,
      weather: checkpoint.weather,
      risk: checkpoint.risk,
    };
  }

  return {
    offset_hours: forecastHour,
    weather: null,
    risk: { overall_risk: "Unknown" },
  };
}

function haversineMiles(a: [number, number], b: [number, number]) {
  const toRadians = (value: number) => (value * Math.PI) / 180;
  const [lon1, lat1] = a;
  const [lon2, lat2] = b;
  const deltaLat = toRadians(lat2 - lat1);
  const deltaLon = toRadians(lon2 - lon1);
  const latitude1 = toRadians(lat1);
  const latitude2 = toRadians(lat2);
  const h =
      Math.sin(deltaLat / 2) ** 2 +
      Math.cos(latitude1) *
      Math.cos(latitude2) *
      Math.sin(deltaLon / 2) ** 2;
  return 2 * 3958.7613 * Math.asin(Math.sqrt(h));
}

function interpolateCoordinate(
    a: [number, number],
    b: [number, number],
    fraction: number,
): [number, number] {
  return [
    a[0] + (b[0] - a[0]) * fraction,
    a[1] + (b[1] - a[1]) * fraction,
  ];
}

// Extract a portion of the original road geometry by cumulative route miles.
// This keeps colored weather segments on the routed road rather than drawing
// straight lines between checkpoint markers.
function sliceRouteGeometry(
    coordinates: [number, number][],
    startMiles: number,
    endMiles: number,
): [number, number][] {
  if (coordinates.length < 2 || endMiles <= startMiles) return [];

  const cumulative = [0];
  for (let index = 1; index < coordinates.length; index += 1) {
    cumulative.push(
        cumulative[index - 1] +
        haversineMiles(coordinates[index - 1], coordinates[index]),
    );
  }

  const totalMiles = cumulative[cumulative.length - 1];
  const start = Math.max(0, Math.min(startMiles, totalMiles));
  const end = Math.max(0, Math.min(endMiles, totalMiles));
  if (end <= start) return [];

  const coordinateAt = (distance: number): [number, number] => {
    for (let index = 1; index < cumulative.length; index += 1) {
      if (cumulative[index] >= distance) {
        const segmentStart = cumulative[index - 1];
        const segmentLength = cumulative[index] - segmentStart;
        const fraction = segmentLength > 0
            ? (distance - segmentStart) / segmentLength
            : 0;
        return interpolateCoordinate(
            coordinates[index - 1],
            coordinates[index],
            fraction,
        );
      }
    }
    return coordinates[coordinates.length - 1];
  };

  const result: [number, number][] = [coordinateAt(start)];
  for (let index = 1; index < coordinates.length - 1; index += 1) {
    if (cumulative[index] > start && cumulative[index] < end) {
      result.push(coordinates[index]);
    }
  }
  result.push(coordinateAt(end));
  return result;
}


function RouteMap({
                    routes,
                    selectedRoute,
                    checkpoints,
                    forecastHour,
                  }: {
  routes: RouteOption[];
  selectedRoute: number;
  checkpoints: RouteCheckpoint[];
  forecastHour: number;
}) {
  const mapContainer = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<MapLibreMap | null>(null);
  const [mapReady, setMapReady] = useState(false);

  // Create the map once and wait for its style to finish loading.
  useEffect(() => {
    if (!mapContainer.current || mapRef.current) return;

    let disposed = false;
    setMapReady(false);

    const map = new maplibregl.Map({
      container: mapContainer.current,
      style: {
        version: 8,
        sources: {
          osm: {
            type: "raster",
            tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"],
            tileSize: 256,
            attribution: "© OpenStreetMap contributors",
          },
        },
        layers: [
          {
            id: "osm",
            type: "raster",
            source: "osm",
          },
        ],
      },
      center: [-98.5, 39.8],
      zoom: 3,
    });

    const handleLoad = () => {
      if (disposed) return;
      map.resize();
      setMapReady(true);
      console.info("MapLibre style loaded and map is ready.");
    };

    map.addControl(new maplibregl.NavigationControl(), "top-right");

    map.on("error", (event) => {
      console.error("MapLibre error:", event.error);
    });

    map.on("load", handleLoad);
    mapRef.current = map;
    window.__spotterMap = map;

    // Handle the unlikely case where the map has already loaded.
    if (map.isStyleLoaded()) {
      handleLoad();
    }

    return () => {
      disposed = true;
      map.off("load", handleLoad);
      map.remove();
      mapRef.current = null;

      if (window.__spotterMap === map) {
        delete window.__spotterMap;
      }
    };
  }, []);

  // Build/update one GeoJSON source and create the route layers only once.
  // Selecting another route does not recreate the source or all map layers.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady || routes.length === 0) return;

    if (!map.isStyleLoaded()) {
      console.warn("Map style is not ready; route data update was skipped.");
      return;
    }

    const features = routes.flatMap((route, index) => {
      const coordinates = route.geometry?.coordinates;

      if (
          route.geometry?.type !== "LineString" ||
          !coordinates ||
          coordinates.length < 2
      ) {
        console.warn(`Route ${index + 1} has invalid or missing LineString geometry.`);
        return [];
      }

      const coordinatesAreValid = coordinates.every(
          (coordinate) =>
              Array.isArray(coordinate) &&
              coordinate.length >= 2 &&
              Number.isFinite(coordinate[0]) &&
              Number.isFinite(coordinate[1]) &&
              Math.abs(coordinate[0]) <= 180 &&
              Math.abs(coordinate[1]) <= 90,
      );

      if (!coordinatesAreValid) {
        console.warn(`Route ${index + 1} contains invalid longitude/latitude values.`);
        return [];
      }

      return [
        {
          type: "Feature" as const,
          properties: {
            routeIndex: index,
            recommended: Boolean(route.is_recommended),
          },
          geometry: {
            type: "LineString" as const,
            coordinates,
          },
        },
      ];
    });

    if (features.length === 0) {
      console.warn("No valid route geometries are available to draw.");
      return;
    }

    const geojson = {
      type: "FeatureCollection" as const,
      features,
    };

    const existingSource = map.getSource("routes-source");

    if (existingSource) {
      // GeoJSONSource.setData updates route data without rebuilding map layers.
      const geojsonSource = existingSource as unknown as {
        setData: (data: typeof geojson) => void;
      };
      geojsonSource.setData(geojson);
    } else {
      map.addSource("routes-source", {
        type: "geojson",
        data: geojson,
      });
    }

    if (!map.getLayer("route-casing")) {
      map.addLayer({
        id: "route-casing",
        type: "line",
        source: "routes-source",
        layout: {
          "line-join": "round",
          "line-cap": "round",
        },
        paint: {
          "line-color": "#ffffff",
          "line-width": 9,
          "line-opacity": 0.95,
        },
      });
    }

    if (!map.getLayer("route-lines")) {
      map.addLayer({
        id: "route-lines",
        type: "line",
        source: "routes-source",
        layout: {
          "line-join": "round",
          "line-cap": "round",
        },
        paint: {
          "line-color": [
            "match",
            ["get", "routeIndex"],
            0, "#3b82f6",
            1, "#8b5cf6",
            2, "#e59b36",
            "#64748b",
          ],
          "line-width": 5,
          "line-opacity": 0.9,
        },
      });
    }

    if (!map.getLayer("selected-route-casing")) {
      map.addLayer({
        id: "selected-route-casing",
        type: "line",
        source: "routes-source",
        filter: ["==", ["get", "routeIndex"], 0],
        layout: {
          "line-join": "round",
          "line-cap": "round",
        },
        paint: {
          "line-color": "#ffffff",
          "line-width": 12,
          "line-opacity": 1,
        },
      });
    }

    if (!map.getLayer("selected-route-line")) {
      map.addLayer({
        id: "selected-route-line",
        type: "line",
        source: "routes-source",
        filter: ["==", ["get", "routeIndex"], 0],
        layout: {
          "line-join": "round",
          "line-cap": "round",
        },
        paint: {
          "line-color": "#16a36a",
          "line-width": 7,
          "line-opacity": 1,
        },
      });
    }

    // Fit the map to all valid route geometries when the route data changes.
    const bounds = new maplibregl.LngLatBounds();
    features.forEach((feature) => {
      feature.geometry.coordinates.forEach((coordinate) => {
        bounds.extend(coordinate);
      });
    });

    if (!bounds.isEmpty()) {
      map.resize();
      map.fitBounds(bounds, {
        padding: 65,
        maxZoom: 10,
        duration: 800,
      });
    }

    console.info("Routes added to MapLibre:", features.length);
    console.info("GeoJSON feature count:", features.length);
    console.info("Route bounds:", bounds.toArray());

    // Check what MapLibre can actually render after source processing and camera movement.
    map.once("idle", () => {
      if (map.getLayer("route-lines")) {
        console.info(
            "Rendered route features:",
            map.queryRenderedFeatures({ layers: ["route-lines"] }).length,
        );
      }
      if (map.getLayer("selected-route-line")) {
        console.info(
            "Rendered selected-route features:",
            map.queryRenderedFeatures({ layers: ["selected-route-line"] }).length,
        );
      }
      console.info("Route source loaded:", map.isSourceLoaded("routes-source"));
    });
  }, [mapReady, routes]);

  // Render selected-route checkpoints and risk-colored road segments for the
  // currently selected forecast hour.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady || !map.isStyleLoaded()) return;

    const selected = routes[selectedRoute];
    const routeCoordinates = selected?.geometry?.coordinates;

    const checkpointFeatures = checkpoints.flatMap((checkpoint) => {
      const longitude = Number(checkpoint.longitude);
      const latitude = Number(checkpoint.latitude);
      if (
          !Number.isFinite(longitude) ||
          !Number.isFinite(latitude) ||
          Math.abs(longitude) > 180 ||
          Math.abs(latitude) > 90
      ) return [];

      const forecast = getCheckpointForecast(checkpoint, forecastHour);
      const weather = forecast.weather ?? undefined;
      const risk = forecast.risk ?? { overall_risk: "Unknown" };

      return [{
        type: "Feature" as const,
        properties: {
          sequence: checkpoint.sequence,
          distanceMiles: checkpoint.distance_from_origin_miles,
          segmentMiles: checkpoint.segment_miles ?? null,
          estimatedArrival: checkpoint.estimated_arrival,
          forecastOffset: forecastHour,
          risk: risk.overall_risk ?? "Unknown",
          windMph: weather?.wind_speed_mph ?? null,
          rainIn: weather?.rain_in ?? null,
          snowIn: weather?.snowfall_in ?? null,
          temperatureC: weather?.temperature_c ?? null,
          forecastTime: forecast.forecast_time ?? weather?.forecast_time ?? null,
          windRisk: risk.conditions?.wind ?? "Unknown",
          rainRisk: risk.conditions?.rain ?? "Unknown",
          snowRisk: risk.conditions?.snow ?? "Unknown",
        },
        geometry: {
          type: "Point" as const,
          coordinates: [longitude, latitude],
        },
      }];
    });

    const checkpointGeojson = {
      type: "FeatureCollection" as const,
      features: checkpointFeatures,
    };

    const existingCheckpointSource = map.getSource("checkpoints-source");
    if (existingCheckpointSource) {
      (existingCheckpointSource as unknown as {
        setData: (data: typeof checkpointGeojson) => void;
      }).setData(checkpointGeojson);
    } else {
      map.addSource("checkpoints-source", {
        type: "geojson",
        data: checkpointGeojson,
      });
    }

    if (!map.getLayer("checkpoint-points")) {
      map.addLayer({
        id: "checkpoint-points",
        type: "circle",
        source: "checkpoints-source",
        paint: {
          "circle-radius": ["interpolate", ["linear"], ["zoom"], 4, 5, 8, 7, 12, 9],
          "circle-color": [
            "match",
            ["get", "risk"],
            "Low", RISK_COLORS.Low,
            "Moderate", RISK_COLORS.Moderate,
            "High", RISK_COLORS.High,
            "Severe", RISK_COLORS.Severe,
            "No Travel", RISK_COLORS["No Travel"],
            RISK_COLORS.Unknown,
          ],
          "circle-stroke-color": "#ffffff",
          "circle-stroke-width": 2,
          "circle-opacity": 1,
        },
      });
    }

    // Build road-following segments from each checkpoint to the next.
    const heatmapFeatures = routeCoordinates && routeCoordinates.length >= 2
        ? checkpoints.slice(0, -1).flatMap((checkpoint, index) => {
          const nextCheckpoint = checkpoints[index + 1];
          const startMiles = checkpoint.distance_from_origin_miles;
          const endMiles = nextCheckpoint.distance_from_origin_miles;
          const segmentCoordinates = sliceRouteGeometry(
              routeCoordinates,
              startMiles,
              endMiles,
          );
          if (segmentCoordinates.length < 2) return [];

          const forecast = getCheckpointForecast(checkpoint, forecastHour);
          const risk = forecast.risk?.overall_risk ?? "Unknown";
          return [{
            type: "Feature" as const,
            properties: {
              segmentIndex: index,
              risk,
              forecastOffset: forecastHour,
            },
            geometry: {
              type: "LineString" as const,
              coordinates: segmentCoordinates,
            },
          }];
        })
        : [];

    const heatmapGeojson = {
      type: "FeatureCollection" as const,
      features: heatmapFeatures,
    };

    const existingHeatmapSource = map.getSource("weather-heatmap-source");
    if (existingHeatmapSource) {
      (existingHeatmapSource as unknown as {
        setData: (data: typeof heatmapGeojson) => void;
      }).setData(heatmapGeojson);
    } else {
      map.addSource("weather-heatmap-source", {
        type: "geojson",
        data: heatmapGeojson,
      });
    }

    if (!map.getLayer("weather-heatmap-casing")) {
      map.addLayer({
        id: "weather-heatmap-casing",
        type: "line",
        source: "weather-heatmap-source",
        layout: { "line-join": "round", "line-cap": "round" },
        paint: {
          "line-color": "#ffffff",
          "line-width": 13,
          "line-opacity": 0.9,
        },
      });
    }

    if (!map.getLayer("weather-heatmap-line")) {
      map.addLayer({
        id: "weather-heatmap-line",
        type: "line",
        source: "weather-heatmap-source",
        layout: { "line-join": "round", "line-cap": "round" },
        paint: {
          "line-color": [
            "match",
            ["get", "risk"],
            "Low", RISK_COLORS.Low,
            "Moderate", RISK_COLORS.Moderate,
            "High", RISK_COLORS.High,
            "Severe", RISK_COLORS.Severe,
            "No Travel", RISK_COLORS["No Travel"],
            RISK_COLORS.Unknown,
          ],
          "line-width": 9,
          "line-opacity": 0.95,
        },
      });
    }

    if (map.getLayer("checkpoint-points")) {
      map.moveLayer("checkpoint-points");
    }

    const popup = new maplibregl.Popup({
      closeButton: true,
      closeOnClick: true,
      maxWidth: "320px",
      offset: 12,
      className: "spotter-checkpoint-popup",
    });

    const handleCheckpointClick = (event: MapLayerMouseEvent) => {
      const feature = event.features?.[0];
      if (!feature) return;

      const properties = feature.properties ?? {};
      const content = document.createElement("div");
      content.className = "checkpoint-popup-content";

      const header = document.createElement("div");
      header.className = "checkpoint-popup-header";

      const title = document.createElement("strong");
      title.className = "checkpoint-popup-title";
      title.textContent = `Checkpoint ${properties.sequence ?? ""}`;
      header.appendChild(title);

      const risk = String(properties.risk ?? "Unknown");
      const riskBadge = document.createElement("span");
      riskBadge.className = "checkpoint-popup-risk";
      riskBadge.textContent = risk;
      riskBadge.style.backgroundColor = `${RISK_COLORS[risk] ?? RISK_COLORS.Unknown}18`;
      riskBadge.style.color = RISK_COLORS[risk] ?? RISK_COLORS.Unknown;
      header.appendChild(riskBadge);
      content.appendChild(header);

      const addRow = (label: string, value: unknown, suffix = "") => {
        const row = document.createElement("div");
        row.className = "checkpoint-popup-row";

        const labelElement = document.createElement("span");
        labelElement.className = "checkpoint-popup-label";
        labelElement.textContent = label;

        const valueElement = document.createElement("span");
        valueElement.className = "checkpoint-popup-value";

        let readableValue = "Unavailable";
        if (value !== null && value !== undefined && value !== "") {
          readableValue = typeof value === "number"
              ? `${Number(value.toFixed(2))}${suffix}`
              : `${String(value)}${suffix}`;
        }
        valueElement.textContent = readableValue;

        row.append(labelElement, valueElement);
        content.appendChild(row);
      };

      const arrival = properties.estimatedArrival
          ? new Date(String(properties.estimatedArrival)).toLocaleString()
          : "Unavailable";

      addRow("Distance from origin", properties.distanceMiles, " mi");
      addRow("Segment length", properties.segmentMiles, " mi");
      addRow("Estimated arrival", arrival);
      addRow("Forecast offset", `+${properties.forecastOffset ?? forecastHour} hours`);
      addRow("Forecast time", properties.forecastTime);
      addRow("Wind", properties.windMph, " mph");
      addRow("Wind category", properties.windRisk);
      addRow("Rain", properties.rainIn, " in/hr");
      addRow("Rain category", properties.rainRisk);
      addRow("Snowfall", properties.snowIn, " in/hr");
      addRow("Snow category", properties.snowRisk);
      addRow("Temperature", properties.temperatureC, " °C");

      popup.setLngLat(event.lngLat).setDOMContent(content).addTo(map);
    };

    const handleMouseEnter = () => { map.getCanvas().style.cursor = "pointer"; };
    const handleMouseLeave = () => { map.getCanvas().style.cursor = ""; };

    map.on("click", "checkpoint-points", handleCheckpointClick);
    map.on("mouseenter", "checkpoint-points", handleMouseEnter);
    map.on("mouseleave", "checkpoint-points", handleMouseLeave);

    console.info("Weather checkpoints rendered:", checkpointFeatures.length);
    console.info("Weather heatmap segments rendered:", heatmapFeatures.length);

    return () => {
      map.off("click", "checkpoint-points", handleCheckpointClick);
      map.off("mouseenter", "checkpoint-points", handleMouseEnter);
      map.off("mouseleave", "checkpoint-points", handleMouseLeave);
      popup.remove();
      map.getCanvas().style.cursor = "";
    };
  }, [mapReady, routes, selectedRoute, checkpoints, forecastHour]);

  // Update the selected route's filters without removing/recreating map layers.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady) return;

    if (map.getLayer("selected-route-casing")) {
      map.setFilter("selected-route-casing", [
        "==",
        ["get", "routeIndex"],
        selectedRoute,
      ]);
    }

    if (map.getLayer("selected-route-line")) {
      map.setFilter("selected-route-line", [
        "==",
        ["get", "routeIndex"],
        selectedRoute,
      ]);
    }

    console.info("Selected map route updated:", selectedRoute);
  }, [mapReady, selectedRoute]);

  return <div ref={mapContainer} className="map-container" />;
}

function App() {
  const [origin, setOrigin] = useState("Dallas, Texas, USA");
  const [destination, setDestination] = useState("Houston, Texas, USA");
  const [departureTime, setDepartureTime] = useState(() => {
    const date = new Date();
    date.setMinutes(date.getMinutes() - date.getTimezoneOffset());
    return date.toISOString().slice(0, 16);
  });
  const [loadWeight, setLoadWeight] = useState("25000");
  const [interval, setInterval] = useState("25");

  const [routes, setRoutes] = useState<RouteOption[]>([]);
  const [selectedRoute, setSelectedRoute] = useState(0);
  const [forecastHour, setForecastHour] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [hasAnalyzed, setHasAnalyzed] = useState(false);

  const recommendedRoute = routes.find((route) => route.is_recommended);
  const selected = routes[selectedRoute];

  async function handleAnalyze(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setLoading(true);
    setHasAnalyzed(false);

    try {
      const payload = {
        origin,
        destination,
        departure_time: new Date(departureTime).toISOString(),
        load_weight_lbs: Number(loadWeight),
        checkpoint_interval_miles: Number(interval),
      };

      const response = await api.post<AnalysisResponse>(
          "/trip-analysis/",
          payload,
      );

      const receivedRoutes = response.data.data.routes || [];

      setRoutes(receivedRoutes);
      setForecastHour(0);
      setSelectedRoute(
          Math.max(
              0,
              receivedRoutes.findIndex((route) => route.is_recommended),
          ),
      );
      setHasAnalyzed(true);
    } catch (err: unknown) {
      if (typeof err === "object" && err !== null && "response" in err) {
        const response = (
            err as { response?: { data?: { error?: string } } }
        ).response;

        setError(
            response?.data?.error ||
            "Unable to analyze this trip. Please try again.",
        );
      } else {
        setError("Unable to connect to the backend API.");
      }
    } finally {
      setLoading(false);
    }
  }

  const forecastRiskSummary = { ...emptyRisk };
  let forecastWeightedRisk = 0;
  let forecastKnownMiles = 0;
  (selected?.checkpoints ?? []).forEach((checkpoint) => {
    const forecast = getCheckpointForecast(checkpoint, forecastHour);
    const riskLevel = forecast.risk?.overall_risk ?? "Unknown";
    const miles = checkpoint.segment_miles ?? 0;
    if (riskLevel in forecastRiskSummary) {
      forecastRiskSummary[riskLevel as keyof RiskSummary] += miles;
    }
    const score = RISK_SCORES[riskLevel];
    if (score !== undefined) {
      forecastWeightedRisk += score * miles;
      forecastKnownMiles += miles;
    }
  });
  const forecastAverageRisk = forecastKnownMiles > 0
      ? (forecastWeightedRisk / forecastKnownMiles).toFixed(2)
      : "N/A";

  return (
      <main className="app-shell">
        <aside className="sidebar">
          <div className="brand">
            <div className="brand-icon">S</div>
            <div>
              <strong>spotter</strong>
              <span>TRUCK ROUTING</span>
            </div>
          </div>

          <div className="sidebar-section-label">WORKSPACE</div>
          <div className="nav-item active">
            <span>◈</span> Route planner
          </div>
          <div className="nav-item">
            <span>◷</span> Trip history
          </div>
          <div className="nav-item">
            <span>⚙</span> Settings
          </div>

          <div className="sidebar-bottom">
            <div className="status-dot" />
            <div>
              <strong>System operational</strong>
              <span>Weather services connected</span>
            </div>
          </div>
        </aside>

        <section className="main-content">
          <header className="topbar">
            <div>
              <span className="breadcrumb">Workspace / </span>
              <strong>Route planner</strong>
            </div>
            <div className="topbar-right">
              <span className="live-indicator" />
              Live planning
            </div>
          </header>

          <div className="page-content">
            <div className="page-heading">
              <div>
                <div className="eyebrow">INTELLIGENT FLEET ROUTING</div>
                <h1>Plan your safest route.</h1>
                <p>
                  Make smarter driving decisions with weather-aware route
                  analysis.
                </p>
              </div>
              <div className="date-label">
                <span>LOCAL DATE</span>
                <strong>
                  {new Intl.DateTimeFormat("en-US", {
                    month: "short",
                    day: "numeric",
                    year: "numeric",
                  }).format(new Date())}
                </strong>
              </div>
            </div>

            <section className="planner-card">
              <div className="section-heading">
                <div>
                  <h2>Trip configuration</h2>
                  <p>Enter your trip details to compare available routes.</p>
                </div>
                <span className="step-label">01 / PLAN</span>
              </div>

              <form onSubmit={handleAnalyze}>
                <div className="form-grid">
                  <label className="field">
                    <span>ORIGIN</span>
                    <input
                        value={origin}
                        onChange={(event) => setOrigin(event.target.value)}
                        placeholder="Enter starting location"
                        required
                    />
                  </label>

                  <label className="field">
                    <span>DESTINATION</span>
                    <input
                        value={destination}
                        onChange={(event) =>
                            setDestination(event.target.value)
                        }
                        placeholder="Enter destination"
                        required
                    />
                  </label>

                  <label className="field">
                    <span>DEPARTURE DATE & TIME</span>
                    <input
                        type="datetime-local"
                        value={departureTime}
                        onChange={(event) =>
                            setDepartureTime(event.target.value)
                        }
                        required
                    />
                  </label>

                  <label className="field">
                    <span>LOAD WEIGHT (LBS)</span>
                    <input
                        type="number"
                        min="1"
                        step="1"
                        value={loadWeight}
                        onChange={(event) => setLoadWeight(event.target.value)}
                        required
                    />
                  </label>

                  <label className="field">
                    <span>CHECKPOINT INTERVAL</span>
                    <select
                        value={interval}
                        onChange={(event) => setInterval(event.target.value)}
                    >
                      <option value="10">Every 10 miles</option>
                      <option value="25">Every 25 miles</option>
                      <option value="50">Every 50 miles</option>
                    </select>
                  </label>

                  <div className="submit-field">
                    <button className="analyze-button" disabled={loading}>
                      {loading ? "Analyzing trip..." : "Analyze routes →"}
                    </button>
                  </div>
                </div>
              </form>

              {error && <div className="error-message">{error}</div>}
            </section>

            {hasAnalyzed && (
                <>
                  <div className="results-heading">
                    <div>
                      <div className="eyebrow">ANALYSIS RESULTS</div>
                      <h2>Route comparison</h2>
                    </div>
                    <span className="route-count">
                  {routes.length} route options
                </span>
                  </div>

                  {recommendedRoute && (
                      <div className="recommendation-banner">
                        <div className="recommendation-icon">✓</div>
                        <div>
                          <strong>Recommended route</strong>
                          <p>
                            {getRouteName(
                                recommendedRoute,
                                routes.indexOf(recommendedRoute),
                            )}{" "}
                            offers the best balance of weather safety and travel
                            time.
                          </p>
                        </div>
                        <span>BEST OPTION</span>
                      </div>
                  )}

                  <div className="route-grid">
                    {routes.map((route, index) => {
                      const summary = route.risk_summary || emptyRisk;

                      return (
                          <button
                              type="button"
                              key={`${getRouteName(route, index)}-${index}`}
                              className={`route-card ${
                                  selectedRoute === index ? "selected" : ""
                              }`}
                              onClick={() => setSelectedRoute(index)}
                          >
                            <div className="route-card-top">
                              <span>ROUTE {index + 1}</span>
                              {route.is_recommended && (
                                  <span className="recommended-tag">RECOMMENDED</span>
                              )}
                            </div>
                            <h3>{getRouteName(route, index)}</h3>
                            <div className="route-metrics">
                              <div>
                                <strong>
                                  {formatDistance(route.distance_miles)}
                                </strong>
                                <span>Distance</span>
                              </div>
                              <div>
                                <strong>
                                  {formatDuration(route.duration_seconds)}
                                </strong>
                                <span>Travel time</span>
                              </div>
                            </div>
                            <div className="risk-mini">
                        <span>
                          <i className="risk-dot low" />
                          Low {summary.Low.toFixed(1)} mi
                        </span>
                              <span>
                          <i className="risk-dot high" />
                          High {summary.High.toFixed(1)} mi
                        </span>
                              <span>
                          <i className="risk-dot severe" />
                          Severe {(summary.Severe + summary["No Travel"]).toFixed(1)} mi
                        </span>
                            </div>
                          </button>
                      );
                    })}
                  </div>

                  {selected && (
                      <section className="forecast-control">
                        <div className="forecast-control-heading">
                          <div>
                            <div className="eyebrow">CORRIDOR WEATHER</div>
                            <h3>48-hour forecast heatmap</h3>
                            <p>Move the slider to update checkpoint conditions and risk-colored route segments.</p>
                          </div>
                          <div className="forecast-hour-value">+{forecastHour}h</div>
                        </div>
                        <input
                            className="forecast-slider"
                            type="range"
                            min="0"
                            max="48"
                            step="1"
                            value={forecastHour}
                            onChange={(event) => setForecastHour(Number(event.target.value))}
                            aria-label="Forecast hours after each checkpoint's planned arrival"
                        />
                        <div className="forecast-slider-labels">
                          <span>Arrival</span>
                          <span>+12 hours</span>
                          <span>+24 hours</span>
                          <span>+36 hours</span>
                          <span>+48 hours</span>
                        </div>
                        <div className="forecast-legend">
                          {(["Low", "Moderate", "High", "Severe", "No Travel", "Unknown"] as const).map((label) => (
                              <span key={label}>
                            <i style={{ background: RISK_COLORS[label] }} />
                                {label}
                          </span>
                          ))}
                        </div>
                      </section>
                  )}

                  {selected && (
                      <div className="results-layout">
                        <section className="map-panel">
                          <div className="panel-heading">
                            <div>
                              <h3>Route map</h3>
                              <p>
                                {origin} → {destination}
                              </p>
                            </div>
                            <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
                              <span className="map-legend">
                                <i /> Selected route
                              </span>
                              <span
                                  style={{
                                    display: "flex",
                                    alignItems: "center",
                                    gap: 7,
                                    color: "#75847a",
                                    fontSize: 10,
                                  }}
                              >
                                <i
                                    style={{
                                      width: 8,
                                      height: 8,
                                      borderRadius: "50%",
                                      background: "#269e6a",
                                      display: "inline-block",
                                    }}
                                />
                                Risk checkpoints
                              </span>
                            </div>
                          </div>
                          <RouteMap
                              routes={routes}
                              selectedRoute={selectedRoute}
                              checkpoints={selected.checkpoints ?? []}
                              forecastHour={forecastHour}
                          />
                          <div className="map-footer">
                            <span>© OpenStreetMap contributors</span>
                            <span>
                              {selected.checkpoints?.length ?? 0} weather checkpoints · MapLibre GL
                            </span>
                          </div>
                        </section>

                        <section className="risk-panel">
                          <div className="panel-heading">
                            <div>
                              <h3>Weather risk summary</h3>
                              <p>Selected route · forecast +{forecastHour}h</p>
                            </div>
                          </div>

                          <div className="risk-score">
                            <div>
                              <span>AVERAGE RISK SCORE</span>
                              <strong>
                                {forecastAverageRisk}
                              </strong>
                            </div>
                            <span className="score-scale">Scale 1–5</span>
                          </div>

                          {(
                              [
                                ["Low", forecastRiskSummary.Low, "low"],
                                ["Moderate", forecastRiskSummary.Moderate, "moderate"],
                                ["High", forecastRiskSummary.High, "high"],
                                ["Severe", forecastRiskSummary.Severe, "severe"],
                                ["No Travel", forecastRiskSummary["No Travel"], "no-travel"],
                                ["Unknown", forecastRiskSummary.Unknown, "unknown"],
                              ] as const
                          ).map(([label, miles, className]) => (
                              <div className="risk-row" key={label}>
                                <div>
                                  <i className={`risk-dot ${className}`} />
                                  <span>{label}</span>
                                </div>
                                <strong>{miles.toFixed(1)} mi</strong>
                              </div>
                          ))}
                        </section>
                      </div>
                  )}
                </>
            )}

            {!hasAnalyzed && (
                <section className="empty-state">
                  <div className="empty-icon">↗</div>
                  <h2>Your route intelligence starts here</h2>
                  <p>
                    Enter your trip details above to see route options, weather
                    conditions, and load-aware safety recommendations.
                  </p>
                </section>
            )}

            <footer className="page-footer">
              SPOTTER <span>·</span> WEATHER-AWARE TRUCK ROUTING
            </footer>
          </div>
        </section>
      </main>
  );
}

export default App;
