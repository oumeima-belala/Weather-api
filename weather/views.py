import logging
from datetime import datetime
from django.core.cache import cache
from decouple import config
import requests
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.throttling import UserRateThrottle, AnonRateThrottle


class WeatherScopedUserThrottle(UserRateThrottle):
    scope = "weather"

class WeatherScopedAnonThrottle(AnonRateThrottle):
    scope = "weather"

logger = logging.getLogger(__name__)
VISUAL_CROSSING_KEY = config("VISUAL_CROSSING_KEY")

class WeatherView(APIView):
    throttle_classes = [WeatherScopedAnonThrottle, WeatherScopedUserThrottle]

    def get(self, request, format=None):

        city = request.query_params.get("city")
        if not city:
            return Response({"detail": "Param 'city' is required"}, status=status.HTTP_400_BAD_REQUEST)

        cache_key = f"weather:{city.lower()}"

        cached = cache.get(cache_key)
        if cached is not None:

            return Response({"source": "cache", "fetched_at": cached.get("fetched_at"), "data": cached.get("data")})

        try:
            url = (
                "https://weather.visualcrossing.com/VisualCrossingWebServices/rest/services/timeline/"
                f"{requests.utils.requote_uri(city)}?unitGroup=metric&include=days&key={VISUAL_CROSSING_KEY}&contentType=json"
            )
            resp = requests.get(url, timeout=5)
        except requests.RequestException as exc:
            logger.exception("Third party API request failed")
            return Response({"detail": "Error contacting weather provider"}, status=status.HTTP_502_BAD_GATEWAY)


        if resp.status_code != 200:

            if resp.status_code == 404:
                return Response({"detail": "City not found by provider"}, status=status.HTTP_404_NOT_FOUND)
            return Response({"detail": "Weather provider error"}, status=status.HTTP_502_BAD_GATEWAY)

        try:
            payload = resp.json()
        except ValueError:
            return Response({"detail": "Invalid response from provider"}, status=status.HTTP_502_BAD_GATEWAY)


        data_to_cache = {
            "fetched_at": datetime.utcnow().isoformat() + "Z",
            "data": payload
        }

        # TTL = 12 hours (12 * 3600 = 43200)
        cache.set(cache_key, data_to_cache, timeout=12 * 3600)

        return Response({"source": "provider", **data_to_cache})
