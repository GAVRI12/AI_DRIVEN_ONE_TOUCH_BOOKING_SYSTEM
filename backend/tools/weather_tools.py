import os
from typing import List, Dict, Any
import requests
from langchain_core.tools import tool
from dotenv import load_dotenv
load_dotenv()

class WeatherForecasterDaily:
    def __init__(self):
        self.base_url = os.getenv('OPEN_METEO_BASE_URL')
        self.geocoding_url = os.getenv('OPEN_METEO_GEOCODING_URL')

    def get_coordinates(self, location_name):
        params = {"name": location_name, "count": 1, "format": "json", "language": "en"}
        try:
            resp = requests.get(self.geocoding_url, params=params, timeout=15)
            resp.raise_for_status()
            data = resp.json()
            if data.get("results"):
                r = data["results"][0]
                return r["latitude"], r["longitude"], f"{r['name']}, {r.get('country', 'Unknown')}"
            return None, None, None
        except requests.RequestException:
            return None, None, None

    def get_weather_forecast(self, latitude, longitude, days=10):
        daily_params = [
            "temperature_2m_max",
            "temperature_2m_min",
            "precipitation_sum",
            "weather_code",
            "windspeed_10m_max",
            "sunrise",
            "sunset",
        ]
        params = {
            "latitude": latitude,
            "longitude": longitude,
            "forecast_days": days,
            "daily": ",".join(daily_params),
            "timezone": "auto",
        }
        try:
            resp = requests.get(self.base_url, params=params, timeout=20)
            resp.raise_for_status()
            return resp.json()
        except requests.RequestException:
            return None

    def get_weather_description(self, code):
        code = int(code)
        weather_codes = {
            0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast",
            45: "Fog", 48: "Depositing rime fog", 51: "Light drizzle", 53: "Moderate drizzle",
            55: "Dense drizzle", 56: "Light freezing drizzle", 57: "Dense freezing drizzle",
            61: "Slight rain", 63: "Moderate rain", 65: "Heavy rain",
            66: "Light freezing rain", 67: "Heavy freezing rain",
            71: "Slight snow", 73: "Moderate snow", 75: "Heavy snow", 77: "Snow grains",
            80: "Slight rain showers", 81: "Moderate rain showers", 82: "Violent rain showers",
            85: "Slight snow showers", 86: "Heavy snow showers",
            95: "Thunderstorm", 96: "Thunderstorm with slight hail", 99: "Thunderstorm with heavy hail",
        }
        return weather_codes.get(code, "Unknown")

    def parse_daily_data(self, weather_json):
        if not weather_json or "daily" not in weather_json:
            return None

        d = weather_json["daily"]
        n = len(d.get("time", []))
        daily = []
        for i in range(n):
            code = d.get("weather_code", [None]*n)[i]
            item = {
                "date": d["time"][i],
                "temperature_2m_min": d.get("temperature_2m_min", [None]*n)[i],
                "temperature_2m_max": d.get("temperature_2m_max", [None]*n)[i],
                "precipitation_sum": d.get("precipitation_sum", [None]*n)[i],
                "windspeed_10m_max": d.get("windspeed_10m_max", [None]*n)[i],
                "sunrise": d.get("sunrise", [None]*n)[i],
                "sunset": d.get("sunset", [None]*n)[i],
                "weather_code": code,
                "weather_description": self.get_weather_description(code if code is not None else -1),
            }
            daily.append(item)
        return daily

    def get_forecast_for_location(self, location_name, days=10):
        if not location_name or not location_name.strip():
            return {"ok": False, "error": "No location provided."}

        lat, lon, resolved = self.get_coordinates(location_name.strip())
        if lat is None or lon is None:
            return {"ok": False, "error": f"Could not find coordinates for '{location_name}'."}

        weather_json = self.get_weather_forecast(lat, lon, days=days)
        if not weather_json:
            return {"ok": False, "error": "Failed to retrieve weather data."}

        daily = self.parse_daily_data(weather_json)

        return {
            "ok": True,
            "location": {
                "query": location_name.strip(),
                "resolved_name": resolved,
                "latitude": lat,
                "longitude": lon,
            },
            "daily_forecast": daily,
        }


# ---------- LangGraph / LangChain Tool ----------
@tool
def weather_forecast_tool(destinations: List[str], days: int = 5) -> Dict[str, Any]:
    """
    Get a multi-day weather forecast for multiple locations.

    Args:
        destinations (List[str]): List of city or location names.
        days (int): Number of forecast days (default: 5, max: 16).

    Returns:
        Dict[str, Any]: Mapping of location -> forecast result.
    """
    wf = WeatherForecasterDaily()
    results = {}
    for place in destinations:
        results[place] = wf.get_forecast_for_location(place, days=days)
    return results
