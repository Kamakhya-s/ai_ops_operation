import os
import requests
from typing import Dict, Any, Optional


class WeatherTool:
    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or os.getenv("OPENWEATHER_API_KEY")

    def get_current(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """
        params expected keys: location (city name) or lat/lon dict with 'lat' and 'lon'
        Returns normalized dict with:
          - location: resolved city name
          - temperature: current temperature (units per 'units' param or 'metric' default)
          - condition: short weather description or None
          - humidity: integer humidity or None
          - raw: original API response
        Raises ValueError for missing params and RuntimeError for HTTP errors.
        """
        # Accept either "location" (city string) or {"lat": ..., "lon": ...}
        location = params.get("location")
        lat = params.get("lat")
        lon = params.get("lon")
        units = params.get("units", "metric")

        if not location and (lat is None or lon is None):
            raise ValueError("Weather tool requires 'location' or both 'lat' and 'lon' parameters")

        url = "https://api.openweathermap.org/data/2.5/weather"
        if location:
            q = f"{location},IN" if "," not in location else location
            request_params = {"q": q, "appid": self.api_key, "units": units}
        else:
            request_params = {"lat": lat, "lon": lon, "appid": self.api_key, "units": units}

        resp = requests.get(url, params=request_params, timeout=15)
        try:
            resp.raise_for_status()
        except Exception as e:
            raise RuntimeError(f"Weather API error: {resp.status_code} {resp.text}") from e

        data = resp.json()
        weather = data.get("weather", [])
        main = data.get("main", {})

        # inside get_current, after data = resp.json()


        normalized = {
            "location": data.get("name") or location or f"{lat},{lon}",
            "temperature": float(main.get("temp")) if main.get("temp") is not None else None,
            "condition": weather[0].get("description") if weather else None,
            "humidity": int(main.get("humidity")) if main.get("humidity") is not None else None,
            "raw": data,
        }
        return normalized