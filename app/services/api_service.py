# # app/services/api_service.py

# import httpx
# import os
# from typing import Dict, Any, Optional, List
# from datetime import datetime, timedelta
# from dotenv import load_dotenv
# import logging

# load_dotenv()
# logger = logging.getLogger("cropeye-chatbot")

# BASE_URL = os.getenv("BASE_URL", "https://cropeye-backend.up.railway.app/api")
# SOIL_API_URL = os.getenv("SOIL_API_URL", "https://main-cropeye.up.railway.app")
# PLOT_API_URL = os.getenv("PLOT_API_URL", "https://admin-cropeye.up.railway.app")
# EVENTS_API_URL = os.getenv("EVENTS_API_URL", "https://events-cropeye.up.railway.app")
# FIELD_API_URL = os.getenv("FIELD_API_URL", "https://sef-cropeye.up.railway.app")
# WEATHER_API_URL = os.getenv("WEATHER_API_URL", "https://weather-cropeye.up.railway.app")

# class APIService:
    
#     def __init__(self, auth_token: Optional[str] = None):
#         self.auth_token = auth_token
#         self.client = httpx.AsyncClient(
#             timeout=30.0,
#             follow_redirects=True)
   
#     def _get_headers(self) -> Dict[str, str]:
#         headers = {
#             "Accept": "application/json",
#             "Content-Type": "application/json"
#         }
#         if self.auth_token:
#             token = str(self.auth_token).strip()
#             if token:
#                 if token.lower().startswith("bearer "):
#                     headers["Authorization"] = token
#                 else:
#                     headers["Authorization"] = f"Bearer {token}"
#         return headers

#     def _masked_token(self) -> str:
#         token = (self.auth_token or "").strip()
#         if not token:
#             return "missing"
#         normalized = token[7:] if token.lower().startswith("bearer ") else token
#         if len(normalized) <= 8:
#             return "***"
#         return f"{normalized[:4]}...{normalized[-4:]}"
  
#     async def get_public_plots(self) -> Dict[str, Any]:
       
#         try:
#             url = f"{BASE_URL}/plots/public/"
#             response = await self.client.get(url) 
#             response.raise_for_status()
#             data = response.json()
#             return data

#         except httpx.HTTPError as e:
#             return {"error": f"Failed to fetch public plots: {str(e)}"}

#     async def get_manager_contact_details(self) -> Dict[str, Any]:
#         """Manager hierarchy + contacts from authenticated user (GET /users/contact-details/)."""
#         url = f"{BASE_URL}/users/contact-details/"
#         headers = self._get_headers()
#         has_auth = "Authorization" in headers
#         logger.info(
#             "[API SERVICE] manager contact-details url=%s auth_header=%s token=%s",
#             url,
#             has_auth,
#             self._masked_token(),
#         )
#         try:
#             response = await self.client.get(url, headers=headers)
#             response.raise_for_status()
#             payload = response.json()
#             summary = (
#                 payload.get("summary")
#                 if isinstance(payload, dict)
#                 else {}
#             )
#             logger.info(
#                 "[API SERVICE] manager contact-details success status=%s summary=%s",
#                 response.status_code,
#                 summary,
#             )
#             return payload if isinstance(payload, dict) else {}
#         except httpx.HTTPStatusError as e:
#             snippet = (e.response.text or "")[:400]
#             logger.error(
#                 "[API SERVICE] manager contact-details HTTP error status=%s body=%s",
#                 e.response.status_code,
#                 snippet,
#             )
#             return {
#                 "error": f"Failed to fetch manager contact details: HTTP {e.response.status_code}",
#                 "status_code": e.response.status_code,
#                 "response_body": snippet,
#             }
#         except httpx.RequestError as e:
#             logger.error(
#                 "[API SERVICE] manager contact-details request failed type=%s detail=%r",
#                 type(e).__name__,
#                 e,
#             )
#             return {
#                 "error": f"Failed to fetch manager contact details: {type(e).__name__}",
#                 "exception_type": type(e).__name__,
#             }

#     async def get_field_officer_agro_stats(
#         self,
#         field_officer_id: Any,
#         end_date: Optional[str] = None,
#     ) -> Optional[Any]:
#         """
#         GET /field-officers/{id}/agroStats on EVENTS_API_URL (not main backend).
#         Same service as Swagger: events-cropeye.../field-officers/{id}/agroStats?end_date=...
#         """
#         if field_officer_id is None:
#             return None
#         fo_id = field_officer_id
#         if not end_date:
#             end_date = datetime.now().strftime("%Y-%m-%d")
#         url = f"{EVENTS_API_URL}/field-officers/{fo_id}/agroStats"
#         params = {"end_date": end_date}
#         headers = self._get_headers()
#         logger.info(
#             "[API SERVICE] field-officer agroStats → GET %s params=%s (fo_id=%s, auth=%s)",
#             url,
#             params,
#             fo_id,
#             bool(headers.get("Authorization")),
#         )
#         try:
#             response = await self.client.get(url, headers=headers, params=params)
#             response.raise_for_status()
#             payload = response.json()
#             if isinstance(payload, dict):
#                 preview = "dict(keys=%s)" % (list(payload.keys())[:12],)
#             elif isinstance(payload, list):
#                 preview = "list(len=%s)" % (len(payload),)
#             else:
#                 preview = type(payload).__name__
#             logger.info(
#                 "[API SERVICE] field-officer agroStats ← success fo_id=%s status=%s payload=%s",
#                 fo_id,
#                 response.status_code,
#                 preview,
#             )
#             return payload
#         except httpx.HTTPStatusError as e:
#             snippet = (e.response.text or "")[:300].replace("\n", " ")
#             logger.warning(
#                 "[API SERVICE] field-officer agroStats ← FAILED fo_id=%s status=%s url=%s body_snippet=%r",
#                 fo_id,
#                 e.response.status_code,
#                 url,
#                 snippet,
#             )
#             return None
#         except httpx.RequestError as e:
#             logger.warning(
#                 "[API SERVICE] field-officer agroStats ← network error fo_id=%s url=%s type=%s",
#                 fo_id,
#                 url,
#                 type(e).__name__,
#             )
#             return None
#         except Exception as e:
#             logger.warning(
#                 "[API SERVICE] field-officer agroStats ← error fo_id=%s url=%s err=%s",
#                 fo_id,
#                 url,
#                 e,
#             )
#             return None

#     # ==================================================
#     # DASHBOARD APIs
#     # ==================================================

#     async def get_stress_events(self, plot_id: str) -> Dict[str, Any]:
#         cache_key = f"stress_{plot_id}"
#         try:
#             url = f"{EVENTS_API_URL}/plots/{plot_id}/stress"

#             response = await self.client.get(
#                 url,
#                 params={"index_type": "NDRE", "threshold": 0.15},
#                 headers=self._get_headers()
#             )
#             response.raise_for_status()
#             data = response.json()
#             return data

#         except httpx.HTTPError as e:
#             return {"error": f"Stress fetch failed: {str(e)}"}

#     # ----------------------------------------------------------------

#     async def get_harvest_status(self, plot_id: str) -> Dict[str, Any]:
#         cache_key = f"harvest_status_{plot_id}"
#         try:
#             url = f"{EVENTS_API_URL}/sugarcane-harvest"
#             response = await self.client.post(
#                 url,
#                 params={"plot_name": plot_id},
#                 headers=self._get_headers()
#             )
#             response.raise_for_status()
#             data = response.json()
#             return data

#         except httpx.HTTPError as e:
#             return {"error": f"Harvest status fetch failed: {str(e)}"}

#     # ----------------------------------------------------------------
#     async def get_agro_stats( self, plot_id: str, end_date: Optional[str] = None) -> Dict[str, Any]:

#         if not end_date:
#             end_date = datetime.now().strftime("%Y-%m-%d")
#         cache_key = f"agro_stats_{plot_id}_{end_date}"
#         try:
#             url = f"{EVENTS_API_URL}/plots/agroStats"
#             response = await self.client.get(
#                 url,
#                 params={
#                     "plot_name": plot_id,
#                     "end_date": end_date
#                 },
#                 headers=self._get_headers()
#             )
#             response.raise_for_status()
#             data = response.json()
#             if plot_id in data:
#                 data = data[plot_id]
#             else:
#                 return {"error": "Plot not found in agro stats"}

#             return data

#         except httpx.HTTPError as e:
#             return {"error": f"Agro stats fetch failed: {str(e)}"}

#     # ----------------------------------------------------------------
#     async def get_field_indices( self, plot_id: str, start_date: Optional[str] = None,end_date: Optional[str] = None) -> Dict[str, Any]:

#         if not end_date:
#             end_date = datetime.now().strftime("%Y-%m-%d")

#         cache_key = f"indices_{plot_id}_{start_date}_{end_date}"
#         try:
#             url = f"{EVENTS_API_URL}/plots/{plot_id}/indices"

#             params = {"end_date": end_date}
#             if start_date:
#                 params["start_date"] = start_date

#             response = await self.client.get(
#                 url,
#                 params=params,
#                 headers=self._get_headers()
#             )
#             response.raise_for_status()
#             data = response.json()
#             formatted = [
#                 {
#                     "date": item.get("date"),
#                     "growth": item.get("NDVI"),
#                     "stress": item.get("NDMI"),
#                     "water": item.get("NDWI"),
#                     "moisture": item.get("NDRE"),
#                 }
#                 for item in data
#             ]
#             return formatted

#         except httpx.HTTPError as e:
#             return {"error": f"Indices fetch failed: {str(e)}"}

#     # ----------------------------------------------------------------

#     async def get_soil_analysis(self, plot_name: str, date: Optional[str] = None, fe_days_back: int = 30 ) -> Dict[str, Any]:
      
#         if date is None:
#             date = datetime.now().strftime("%Y-%m-%d")
#         cache_key = f"soil_analysis_{plot_name}_{date}"
   
#         try:
#             url = f"{SOIL_API_URL}/analyze"
#             params = {
#                 "plot_name": plot_name,
#                 "date": date,
#                 "fe_days_back": fe_days_back
#             }
#             print(f"[API SERVICE] Making API call to {url} with params: {params}")
#             response = await self.client.post(url, params=params, headers=self._get_headers())
#             response.raise_for_status()
#             return response.json()
          
#         except httpx.HTTPStatusError as e:
#             print(f"[API SERVICE] HTTP error for {plot_name}: {e.response.status_code} - {e.response.text}")
#             return {
#                 "error": f"HTTP {e.response.status_code}: Failed to fetch soil analysis",
#             }
        
#     # ----------------------------------------------------------------

#     async def get_npk_requirements(
#         self,
#         plot_name: str,
#         end_date: Optional[str] = None
#     ) -> Dict[str, Any]:
        
#         if end_date is None:
#             end_date = datetime.now().strftime("%Y-%m-%d")
#         cache_key = f"npk_requirements_{plot_name}_{end_date}"
#         try:
#             url = f"{SOIL_API_URL}/required-n/{plot_name}"
#             params = {"end_date": end_date}
#             response = await self.client.post(url, params=params, headers=self._get_headers())

#             response.raise_for_status()
#             data = response.json()
           
#             return data

#         except httpx.HTTPError as e:
#             return {"error": f"Failed to fetch NPK requirements: {str(e)}"}
#     # ----------------------------------------------------------------

#     async def get_npk_analysis(
#         self,
#         plot_name: str,
#         end_date: Optional[str] = None,
#         days_back: int = 7
#     ) -> Dict[str, Any]:
       
#         if end_date is None:
#             end_date = datetime.now().strftime("%Y-%m-%d")
#         cache_key = f"npk_analysis_{plot_name}_{end_date}_{days_back}"
        
#         try:
#             url = f"{SOIL_API_URL}/analyze-npk/{plot_name}"
#             params = {
#                 "end_date": end_date,
#                 "days_back": days_back
#             }
#             response = await self.client.post(url, params=params, headers=self._get_headers())
#             response.raise_for_status()
#             data = response.json()

#             return data
#         except httpx.HTTPError as e:
#             return {"error": f"Failed to fetch NPK analysis: {str(e)}"}

#     # ==================================================
#     # MAP APIs (Spatial Intelligence)
#     # ==================================================

#     async def get_soil_moisture_map(self, plot_name: str, end_date: str = None) -> dict:
        
#         end_date = end_date or datetime.now().strftime("%Y-%m-%d")
#         cache_key = f"soil_moisture_map_{plot_name}_{end_date}"
    
#         print(f"[SOIL MAP] plot_name={plot_name}, end_date={end_date}")
#         try:
#             url = f"{PLOT_API_URL}/SoilMoisture"
#             params = {
#                 "plot_name": plot_name,
#                 "end_date": end_date
#             }
#             print("API data")
#             response = await self.client.post(url, params=params, headers=self._get_headers())
#             response.raise_for_status()

#             data = response.json()
#             pixel = data.get("pixel_summary", {})
#             feature = data.get("features", [{}])[0]
#             properties = feature.get("properties", {})

#             filtered = {
#                 "pixel_summary": {
#                     "less_pixel_percentage": pixel.get("less_pixel_percentage"),
#                     "adequate_pixel_percentage": pixel.get("adequate_pixel_percentage"),
#                     "excellent_pixel_percentage": pixel.get("excellent_pixel_percentage"),
#                     "excess_pixel_percentage": pixel.get("excess_pixel_percentage"),
#                     "shallow_water_pixel_percentage": pixel.get("shallow_water_pixel_percentage"),
#                 },
#                 "features": [
#                     {
#                         "properties": {
#                             "tile_url": properties.get("tile_url")
#                         }
#                     }
#                 ]
#             }
#             return filtered
#         except httpx.HTTPError as e:
#             return {"error": f"Failed to fetch soil moisture map: {str(e)}"}

#     # ----------------------------------------------------------------
    
#     async def get_water_uptake_map(self, plot_id: str, end_date: Optional[str] = None) -> dict:
        
#         end_date = end_date or datetime.now().strftime("%Y-%m-%d")
#         cache_key = f"water_uptake_map_{plot_id}_{end_date}"

#         try:
#             response = await self.client.post(
#                 f"{PLOT_API_URL}/wateruptake",
#                 params={"plot_name": plot_id, "end_date": end_date},
#                 headers=self._get_headers()
#             )
#             response.raise_for_status()
#             data = response.json()
        
#             pixel = data.get("pixel_summary", {})
#             feature = data.get("features", [{}])[0]
#             properties = feature.get("properties", {})

#             filtered = {
#                 "pixel_summary": {
#                     "deficient_pixel_percentage": pixel.get("deficient_pixel_percentage"),
#                     "less_pixel_percentage": pixel.get("less_pixel_percentage"),
#                     "adequat_pixel_percentage": pixel.get("adequat_pixel_percentage"),  # Note: API uses "adequat" not "adequate"
#                     "excellent_pixel_percentage": pixel.get("excellent_pixel_percentage"),
#                     "excess_pixel_percentage": pixel.get("excess_pixel_percentage"),
#                 },
#                 "features": [
#                     {
#                         "properties": {
#                             "tile_url": properties.get("tile_url")
#                         }
#                     }
#                 ]
#             }
#             return filtered
#         except httpx.HTTPError as e:
#             return {"error": f"Water uptake map fetch failed: {str(e)}"}
   

#     # ----------------------------------------------------------------
    
#     async def get_pest_map(self, plot_id: str, end_date: Optional[str] = None) -> dict:
        
#         end_date = end_date or datetime.now().strftime("%Y-%m-%d")
#         cache_key = f"pest_map_{plot_id}_{end_date}"

#         try:
#             response = await self.client.post(
#                 f"{PLOT_API_URL}/pest-detection",
#                 params={"plot_name": plot_id, "end_date": end_date},
#                 headers=self._get_headers()
#             )
#             response.raise_for_status()
#             data = response.json()
#             pixel = data.get("pixel_summary", {})
#             feature = data.get("features", [{}])[0]
#             properties = feature.get("properties", {})

#             filtered = {
#                 "pixel_summary": {
#                     "chewing_affected_pixel_percentage": pixel.get("chewing_affected_pixel_percentage"),
#                     "sucking_affected_pixel_percentage": pixel.get("sucking_affected_pixel_percentage"),
#                     "fungi_affected_pixel_percentage": pixel.get("fungi_affected_pixel_percentage"),
#                     "SoilBorn_affected_pixel_percentage": pixel.get("SoilBorn_affected_pixel_percentage"),
#                 },
#                 "features": [
#                     {
#                         "properties": {
#                             "tile_url": properties.get("tile_url")
#                         }
#                     }
#                 ]
#             }
#             return filtered

#         except httpx.HTTPError as e:
#             return {"error": f"Pest map fetch failed: {str(e)}"}

#     # ----------------------------------------------------------------
    
#     async def get_growth_map(self, plot_id: str, end_date: Optional[str] = None) -> dict:
        
#         end_date = end_date or datetime.now().strftime("%Y-%m-%d")
#         cache_key = f"growth_map_{plot_id}_{end_date}"

#         try:
#             response = await self.client.post(
#                 f"{PLOT_API_URL}/analyze_Growth",
#                 params={
#                     "plot_name": plot_id,
#                     "end_date": end_date
#                 },
#                 headers=self._get_headers()
#             )
#             response.raise_for_status()            
#             data = response.json()

#             pixel = data.get("pixel_summary", {})
#             feature = data.get("features", [{}])[0]
#             properties = feature.get("properties", {})

#             filtered = {
#                 "pixel_summary": {
#                     "weak_pixel_percentage": pixel.get("weak_pixel_percentage"),
#                     "stress_pixel_percentage": pixel.get("stress_pixel_percentage"),
#                     "moderate_pixel_percentage": pixel.get("moderate_pixel_percentage"),
#                     "healthy_pixel_percentage": pixel.get("healthy_pixel_percentage"),
#                 },
#                 "features": [
#                     {
#                         "properties": {
#                             "tile_url": properties.get("tile_url")
#                         }
#                     }
#                 ]
#             }
#             return filtered

#         except httpx.HTTPError as e:
#             return {"error": f"Growth map fetch failed: {str(e)}"}

#     # ----------------------------------------------------------------
    
#     async def get_pest_detection(self, plot_id: str, end_date: Optional[str] = None, days_back: int = 7) -> dict:
        
#         if end_date is None:
#             end_date = datetime.now().strftime("%Y-%m-%d")
            
#         cache_key = f"pest_detection_{plot_id}_{end_date}_{days_back}"
#         try:
#             url = f"{PLOT_API_URL}/pest-detection"
#             params = {
#                 "plot_name": plot_id,
#                 "end_date": end_date,
#                 "days_back": days_back
#             }
            
#             response = await self.client.post(
#                 url,
#                 params=params,
#                 headers=self._get_headers()
#             )
#             response.raise_for_status()
#             data = response.json()
#             return data
            
#         except httpx.HTTPError as e:
#             return {"error": f"Pest detection fetch failed: {str(e)}"}

#     # ----------------------------------------------------------------

#     async def get_soil_moisture_timeseries(self, plot_name: str) -> dict:
       
#         today = datetime.now().strftime("%Y-%m-%d")
#         cache_key = f"field_soil_moisture_{plot_name}"

#         url = f"{FIELD_API_URL}/soil-moisture/{plot_name}"  
#         headers = self._get_headers()

#         try:          
#             response = await self.client.post(url, headers=self._get_headers())
#             response.raise_for_status()
#             data = response.json()
#             return data
#         except httpx.HTTPError as e:
#             return {"error": f"Failed to fetch field soil moisture: {str(e)}"}

#     # ----------------------------------------------------------------

#     async def get_evapotranspiration(self, plot_id: str) -> Dict[str, Any]:
        
#         today = datetime.now().strftime("%Y-%m-%d")
#         start_date = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d")
#         cache_key = f"et_{plot_id}_{start_date}_{today}"

#         url = f"{FIELD_API_URL}/plots/{plot_id}/compute-et/"
#         try:
#             url = f"{FIELD_API_URL}/plots/{plot_id}/compute-et/"
#             body = {
#                 "plot_name": plot_id,
#                 "start_date": start_date,
#                 "end_date": today,
#             }
#             response = await self.client.post(
#                 url,
#                 json=body,
#                 headers=self._get_headers()
#             )
#             response.raise_for_status()
#             data = response.json()
#             return data

#         except httpx.HTTPError as e:
#             return {"error": f"ET fetch failed: {str(e)}"}
        
#     # ----------------------------------------------------------------

#     async def get_current_weather(self, plot_id: str, lat: float, lon: float) -> Dict[str, Any]:
      
#         cache_key = f"current_weather_{plot_id}"
#         try:
#             url = f"{WEATHER_API_URL}/current-weather"
#             params = {
#                 "plot_id": plot_id, 
#                 "lat": lat,
#                 "lon": lon, 
#             }
#             response = await self.client.get(
#                 url,
#                 params=params,
#                 headers=self._get_headers()
#             )
#             response.raise_for_status()
#             data = response.json()
#             return data

#         except httpx.HTTPError as e:
#             return {"error": f"Failed to fetch current weather: {str(e)}"}

#     # ----------------------------------------------------------------
#     async def get_weather_forecast(self, plot_id: str, lat: float, lon: float) -> Dict[str, Any]:
       
#         cache_key = f"weather_forecast_{plot_id}"
#         try:
#             url = f"{WEATHER_API_URL}/forecast"
#             params = {
#                 "plot_id": plot_id, 
#                 "lat": lat,
#                 "lon": lon
#             }
#             response = await self.client.get(
#                 url,
#                 params=params,
#                 headers=self._get_headers()
#             )
#             response.raise_for_status()
#             data = response.json()
#             return data
#         except httpx.HTTPError as e:
#             return {"error": f"Failed to fetch weather forecast: {str(e)}"}

#     # ----------------------------------------------------------------
#     async def get_field_analysis(self, plot_name: str, end_date: str=None, days_back: int=7) -> Dict[str, Any]:
       
#         if end_date is None:
#             end_date = datetime.now().strftime("%Y-%m-%d")

#         cache_key = f"field_analysis_{plot_name}_{end_date}_{days_back}"

#         try:
#             base_url = os.getenv("FIELD_ANALYSIS_URL") or FIELD_API_URL or PLOT_API_URL
#             url = f"{base_url}/analyze"

#             params = {
#                 "plot_name": plot_name,
#                 "end_date": end_date,
#                 "days_back": days_back
#             }

#             response = await self.client.get(url, params=params, headers=self._get_headers())
       
#             if response.status_code == 404:
#                 return {"error": f"Field analysis endpoint not found at {url}. Please check if the endpoint exists or if FIELD_ANALYSIS_URL environment variable needs to be set."}
            
#             response.raise_for_status()

#             data = response.json()

#             field_data = None

#             if isinstance(data, list):
#                 plot_data = [
#                     item for item in data
#                     if str(item.get("plot_name") or item.get("plot") or item.get("name")) == str(plot_name)
#                 ]

#                 if plot_data:
#                     plot_data.sort(key=lambda x: x.get("date") or "", reverse=True)
#                     field_data = plot_data[0]
#             elif isinstance(data, dict):
#                 field_data = data

#             if not field_data:
#                 return {"error": "No field analysis data found for this plot"}

#             result = {
#                 "plot_name": plot_name,
#                 "overall_health": field_data.get("overall_health", 0),
#                 "health_status": field_data.get("health_status", "Unknown"),
#                 "statistics": {
#                     "mean": field_data.get("statistics", {}).get("mean", 0)
#                 }
#             }

#             return result

#         except httpx.HTTPStatusError as e:
#             return {"error": f"HTTP {e.response.status_code}: Failed to fetch field analysis - {str(e)}"}
#         except httpx.RequestError as e:
#             return {"error": f"Request failed: {str(e)}"}
#         except Exception as e:
#             return {"error": f"Unexpected error: {str(e)}"}

#     # ----------------------------------------------------------------
#     async def close(self):
#         """Close the HTTP client"""
#         await self.client.aclose()

# api_service: Optional[APIService] = None

# def get_api_service(auth_token: Optional[str] = None) -> APIService:
#     """Get or create API service instance"""
#     global api_service
#     if api_service is None or (auth_token and api_service.auth_token != auth_token):
#         if api_service:
#             import asyncio
#             asyncio.create_task(api_service.close())
#         api_service = APIService(auth_token=auth_token)
#     return api_service


# app/services/api_service.py

import httpx
import os
from typing import Dict, Any, Optional, List
from datetime import datetime, timedelta
from dotenv import load_dotenv
import logging

load_dotenv()
logger = logging.getLogger("cropeye-chatbot")

BASE_URL = os.getenv("BASE_URL", "https://cropeye-backendd.up.railway.app/api")
SOIL_API_URL = os.getenv("SOIL_API_URL", "https://main-cropeye.up.railway.app")
PLOT_API_URL = os.getenv("PLOT_API_URL", "https://admin-cropeye.up.railway.app")
EVENTS_API_URL = os.getenv("EVENTS_API_URL", "https://events-cropeye.up.railway.app")
FIELD_API_URL = os.getenv("FIELD_API_URL", "https://sef-cropeye.up.railway.app")
WEATHER_API_URL = os.getenv("WEATHER_API_URL", "https://weather-cropeye.up.railway.app")

class APIService:
    
    def __init__(self, auth_token: Optional[str] = None):
        self.auth_token = auth_token
        self.client = httpx.AsyncClient(
            timeout=30.0,
            follow_redirects=True)
   
    def _get_headers(self) -> Dict[str, str]:
        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json"
        }
        if self.auth_token:
            token = str(self.auth_token).strip()
            if token:
                if token.lower().startswith("bearer "):
                    headers["Authorization"] = token
                else:
                    headers["Authorization"] = f"Bearer {token}"
        return headers

    def _masked_token(self) -> str:
        token = (self.auth_token or "").strip()
        if not token:
            return "missing"
        normalized = token[7:] if token.lower().startswith("bearer ") else token
        if len(normalized) <= 8:
            return "***"
        return f"{normalized[:4]}...{normalized[-4:]}"
  
    async def get_public_plots(self) -> Dict[str, Any]:
       
        try:
            url = f"{BASE_URL}/plots/public/"
            response = await self.client.get(url) 
            response.raise_for_status()
            data = response.json()
            return data

        except httpx.HTTPError as e:
            return {"error": f"Failed to fetch public plots: {str(e)}"}

    async def get_manager_contact_details(self) -> Dict[str, Any]:
        """Manager hierarchy + contacts from authenticated user (GET /users/contact-details/)."""
        url = f"{BASE_URL}/users/contact-details/"
        headers = self._get_headers()
        has_auth = "Authorization" in headers
        logger.info(
            "[API SERVICE] manager contact-details url=%s auth_header=%s token=%s",
            url,
            has_auth,
            self._masked_token(),
        )
        try:
            response = await self.client.get(url, headers=headers)
            response.raise_for_status()
            payload = response.json()
            summary = (
                payload.get("summary")
                if isinstance(payload, dict)
                else {}
            )
            logger.info(
                "[API SERVICE] manager contact-details success status=%s summary=%s",
                response.status_code,
                summary,
            )
            return payload if isinstance(payload, dict) else {}
        except httpx.HTTPStatusError as e:
            snippet = (e.response.text or "")[:400]
            logger.error(
                "[API SERVICE] manager contact-details HTTP error status=%s body=%s",
                e.response.status_code,
                snippet,
            )
            return {
                "error": f"Failed to fetch manager contact details: HTTP {e.response.status_code}",
                "status_code": e.response.status_code,
                "response_body": snippet,
            }
        except httpx.RequestError as e:
            logger.error(
                "[API SERVICE] manager contact-details request failed type=%s detail=%r",
                type(e).__name__,
                e,
            )
            return {
                "error": f"Failed to fetch manager contact details: {type(e).__name__}",
                "exception_type": type(e).__name__,
            }

    async def get_field_officer_agro_stats(
        self,
        field_officer_id: Any,
        end_date: Optional[str] = None,
    ) -> Optional[Any]:
        """
        GET /field-officers/{id}/agroStats on EVENTS_API_URL (not main backend).
        Same service as Swagger: events-cropeye.../field-officers/{id}/agroStats?end_date=...
        """
        if field_officer_id is None:
            return None
        fo_id = field_officer_id
        if not end_date:
            end_date = datetime.now().strftime("%Y-%m-%d")
        url = f"{EVENTS_API_URL}/field-officers/{fo_id}/agroStats"
        params = {"end_date": end_date}
        headers = self._get_headers()
        logger.info(
            "[API SERVICE] field-officer agroStats → GET %s params=%s (fo_id=%s, auth=%s)",
            url,
            params,
            fo_id,
            bool(headers.get("Authorization")),
        )
        try:
            response = await self.client.get(url, headers=headers, params=params)
            response.raise_for_status()
            payload = response.json()
            if isinstance(payload, dict):
                preview = "dict(keys=%s)" % (list(payload.keys())[:12],)
            elif isinstance(payload, list):
                preview = "list(len=%s)" % (len(payload),)
            else:
                preview = type(payload).__name__
            logger.info(
                "[API SERVICE] field-officer agroStats ← success fo_id=%s status=%s payload=%s",
                fo_id,
                response.status_code,
                preview,
            )
            return payload
        except httpx.HTTPStatusError as e:
            snippet = (e.response.text or "")[:300].replace("\n", " ")
            logger.warning(
                "[API SERVICE] field-officer agroStats ← FAILED fo_id=%s status=%s url=%s body_snippet=%r",
                fo_id,
                e.response.status_code,
                url,
                snippet,
            )
            return None
        except httpx.RequestError as e:
            logger.warning(
                "[API SERVICE] field-officer agroStats ← network error fo_id=%s url=%s type=%s",
                fo_id,
                url,
                type(e).__name__,
            )
            return None
        except Exception as e:
            logger.warning(
                "[API SERVICE] field-officer agroStats ← error fo_id=%s url=%s err=%s",
                fo_id,
                url,
                e,
            )
            return None

    # ==================================================
    # DASHBOARD APIs
    # ==================================================

    async def get_stress_events(self, plot_id: str) -> Dict[str, Any]:
        cache_key = f"stress_{plot_id}"
        try:
            url = f"{EVENTS_API_URL}/plots/{plot_id}/stress"

            response = await self.client.get(
                url,
                params={"index_type": "NDRE", "threshold": 0.15},
                headers=self._get_headers()
            )
            response.raise_for_status()
            data = response.json()
            return data

        except httpx.HTTPError as e:
            return {"error": f"Stress fetch failed: {str(e)}"}

    # ----------------------------------------------------------------

    async def get_harvest_status(self, plot_id: str) -> Dict[str, Any]:
        cache_key = f"harvest_status_{plot_id}"
        try:
            url = f"{EVENTS_API_URL}/sugarcane-harvest"
            response = await self.client.post(
                url,
                params={"plot_name": plot_id},
                headers=self._get_headers()
            )
            response.raise_for_status()
            data = response.json()
            return data

        except httpx.HTTPError as e:
            return {"error": f"Harvest status fetch failed: {str(e)}"}

    # ----------------------------------------------------------------
    async def get_agro_stats( self, plot_id: str, end_date: Optional[str] = None) -> Dict[str, Any]:

        if not end_date:
            end_date = datetime.now().strftime("%Y-%m-%d")
        cache_key = f"agro_stats_{plot_id}_{end_date}"
        try:
            url = f"{EVENTS_API_URL}/plots/{plot_id}/agroStats"
            response = await self.client.get(
                url,
                params={"end_date": end_date},
                headers=self._get_headers()
            )
            response.raise_for_status()
            data = response.json()
            if isinstance(data, dict) and plot_id in data:
                data = data[plot_id]
            elif not isinstance(data, dict):
                return {"error": "Plot not found in agro stats"}

            return data

        except httpx.HTTPError as e:
            return {"error": f"Agro stats fetch failed: {str(e)}"}

    # ----------------------------------------------------------------
    async def get_field_indices( self, plot_id: str, start_date: Optional[str] = None,end_date: Optional[str] = None) -> Dict[str, Any]:

        if not end_date:
            end_date = datetime.now().strftime("%Y-%m-%d")

        cache_key = f"indices_{plot_id}_{start_date}_{end_date}"
        try:
            url = f"{EVENTS_API_URL}/plots/{plot_id}/indices"

            params = {"end_date": end_date}
            if start_date:
                params["start_date"] = start_date

            response = await self.client.get(
                url,
                params=params,
                headers=self._get_headers()
            )
            response.raise_for_status()
            data = response.json()
            formatted = [
                {
                    "date": item.get("date"),
                    "growth": item.get("NDVI"),
                    "stress": item.get("NDMI"),
                    "water": item.get("NDWI"),
                    "moisture": item.get("NDRE"),
                }
                for item in data
            ]
            return formatted

        except httpx.HTTPError as e:
            return {"error": f"Indices fetch failed: {str(e)}"}

    # ----------------------------------------------------------------

    async def get_soil_analysis(self, plot_name: str, date: Optional[str] = None, fe_days_back: int = 30 ) -> Dict[str, Any]:
      
        if date is None:
            date = datetime.now().strftime("%Y-%m-%d")
        cache_key = f"soil_analysis_{plot_name}_{date}"
   
        try:
            url = f"{SOIL_API_URL}/analyze"
            params = {
                "plot_name": plot_name,
                "date": date,
                "fe_days_back": fe_days_back
            }
            print(f"[API SERVICE] Making API call to {url} with params: {params}")
            response = await self.client.post(url, params=params, headers=self._get_headers())
            response.raise_for_status()
            return response.json()
          
        except httpx.HTTPStatusError as e:
            print(f"[API SERVICE] HTTP error for {plot_name}: {e.response.status_code} - {e.response.text}")
            return {
                "error": f"HTTP {e.response.status_code}: Failed to fetch soil analysis",
            }
        
    # ----------------------------------------------------------------

    async def get_npk_requirements(
        self,
        plot_name: str,
        end_date: Optional[str] = None
    ) -> Dict[str, Any]:
        
        if end_date is None:
            end_date = datetime.now().strftime("%Y-%m-%d")
        cache_key = f"npk_requirements_{plot_name}_{end_date}"
        try:
            url = f"{SOIL_API_URL}/required-n/{plot_name}"
            params = {"end_date": end_date}
            response = await self.client.post(url, params=params, headers=self._get_headers())

            response.raise_for_status()
            data = response.json()
           
            return data

        except httpx.HTTPError as e:
            return {"error": f"Failed to fetch NPK requirements: {str(e)}"}
    # ----------------------------------------------------------------

    async def get_npk_analysis(
        self,
        plot_name: str,
        end_date: Optional[str] = None,
        days_back: int = 7
    ) -> Dict[str, Any]:
       
        if end_date is None:
            end_date = datetime.now().strftime("%Y-%m-%d")
        cache_key = f"npk_analysis_{plot_name}_{end_date}_{days_back}"
        
        try:
            url = f"{SOIL_API_URL}/analyze-npk/{plot_name}"
            params = {
                "end_date": end_date,
                "days_back": days_back
            }
            response = await self.client.post(url, params=params, headers=self._get_headers())
            response.raise_for_status()
            data = response.json()

            return data
        except httpx.HTTPError as e:
            return {"error": f"Failed to fetch NPK analysis: {str(e)}"}

    # ==================================================
    # MAP APIs (Spatial Intelligence)
    # ==================================================

    async def get_soil_moisture_map(self, plot_name: str, end_date: str = None) -> dict:
        
        end_date = end_date or datetime.now().strftime("%Y-%m-%d")
        cache_key = f"soil_moisture_map_{plot_name}_{end_date}"
    
        print(f"[SOIL MAP] plot_name={plot_name}, end_date={end_date}")
        try:
            url = f"{PLOT_API_URL}/SoilMoisture"
            params = {
                "plot_name": plot_name,
                "end_date": end_date
            }
            print("API data")
            response = await self.client.post(url, params=params, headers=self._get_headers())
            response.raise_for_status()

            data = response.json()
            pixel = data.get("pixel_summary", {})
            feature = data.get("features", [{}])[0]
            properties = feature.get("properties", {})

            filtered = {
                "pixel_summary": {
                    "less_pixel_percentage": pixel.get("less_pixel_percentage"),
                    "adequate_pixel_percentage": pixel.get("adequate_pixel_percentage"),
                    "excellent_pixel_percentage": pixel.get("excellent_pixel_percentage"),
                    "excess_pixel_percentage": pixel.get("excess_pixel_percentage"),
                    "shallow_water_pixel_percentage": pixel.get("shallow_water_pixel_percentage"),
                },
                "features": [
                    {
                        "properties": {
                            "tile_url": properties.get("tile_url")
                        }
                    }
                ]
            }
            return filtered
        except httpx.HTTPError as e:
            return {"error": f"Failed to fetch soil moisture map: {str(e)}"}

    # ----------------------------------------------------------------
    
    async def get_water_uptake_map(self, plot_id: str, end_date: Optional[str] = None) -> dict:
        
        end_date = end_date or datetime.now().strftime("%Y-%m-%d")
        cache_key = f"water_uptake_map_{plot_id}_{end_date}"

        try:
            response = await self.client.post(
                f"{PLOT_API_URL}/wateruptake",
                params={"plot_name": plot_id, "end_date": end_date},
                headers=self._get_headers()
            )
            response.raise_for_status()
            data = response.json()
        
            pixel = data.get("pixel_summary", {})
            feature = data.get("features", [{}])[0]
            properties = feature.get("properties", {})

            filtered = {
                "pixel_summary": {
                    "deficient_pixel_percentage": pixel.get("deficient_pixel_percentage"),
                    "less_pixel_percentage": pixel.get("less_pixel_percentage"),
                    "adequat_pixel_percentage": pixel.get("adequat_pixel_percentage"),  # Note: API uses "adequat" not "adequate"
                    "excellent_pixel_percentage": pixel.get("excellent_pixel_percentage"),
                    "excess_pixel_percentage": pixel.get("excess_pixel_percentage"),
                },
                "features": [
                    {
                        "properties": {
                            "tile_url": properties.get("tile_url")
                        }
                    }
                ]
            }
            return filtered
        except httpx.HTTPError as e:
            return {"error": f"Water uptake map fetch failed: {str(e)}"}
   

    # ----------------------------------------------------------------
    
    async def get_pest_map(self, plot_id: str, end_date: Optional[str] = None) -> dict:
        
        end_date = end_date or datetime.now().strftime("%Y-%m-%d")
        cache_key = f"pest_map_{plot_id}_{end_date}"

        try:
            response = await self.client.post(
                f"{PLOT_API_URL}/pest-detection",
                params={"plot_name": plot_id, "end_date": end_date},
                headers=self._get_headers()
            )
            response.raise_for_status()
            data = response.json()
            pixel = data.get("pixel_summary", {})
            feature = data.get("features", [{}])[0]
            properties = feature.get("properties", {})

            filtered = {
                "pixel_summary": {
                    "chewing_affected_pixel_percentage": pixel.get("chewing_affected_pixel_percentage"),
                    "sucking_affected_pixel_percentage": pixel.get("sucking_affected_pixel_percentage"),
                    "fungi_affected_pixel_percentage": pixel.get("fungi_affected_pixel_percentage"),
                    "SoilBorn_affected_pixel_percentage": pixel.get("SoilBorn_affected_pixel_percentage"),
                },
                "features": [
                    {
                        "properties": {
                            "tile_url": properties.get("tile_url")
                        }
                    }
                ]
            }
            return filtered

        except httpx.HTTPError as e:
            return {"error": f"Pest map fetch failed: {str(e)}"}

    # ----------------------------------------------------------------
    
    async def get_growth_map(self, plot_id: str, end_date: Optional[str] = None) -> dict:
        
        end_date = end_date or datetime.now().strftime("%Y-%m-%d")
        cache_key = f"growth_map_{plot_id}_{end_date}"

        try:
            response = await self.client.post(
                f"{PLOT_API_URL}/analyze_Growth",
                params={
                    "plot_name": plot_id,
                    "end_date": end_date
                },
                headers=self._get_headers()
            )
            response.raise_for_status()            
            data = response.json()

            pixel = data.get("pixel_summary", {})
            feature = data.get("features", [{}])[0]
            properties = feature.get("properties", {})

            filtered = {
                "pixel_summary": {
                    "weak_pixel_percentage": pixel.get("weak_pixel_percentage"),
                    "stress_pixel_percentage": pixel.get("stress_pixel_percentage"),
                    "moderate_pixel_percentage": pixel.get("moderate_pixel_percentage"),
                    "healthy_pixel_percentage": pixel.get("healthy_pixel_percentage"),
                },
                "features": [
                    {
                        "properties": {
                            "tile_url": properties.get("tile_url")
                        }
                    }
                ]
            }
            return filtered

        except httpx.HTTPError as e:
            return {"error": f"Growth map fetch failed: {str(e)}"}

    # ----------------------------------------------------------------
    
    async def get_pest_detection(self, plot_id: str, end_date: Optional[str] = None, days_back: int = 7) -> dict:
        
        if end_date is None:
            end_date = datetime.now().strftime("%Y-%m-%d")
            
        cache_key = f"pest_detection_{plot_id}_{end_date}_{days_back}"
        try:
            url = f"{PLOT_API_URL}/pest-detection"
            params = {
                "plot_name": plot_id,
                "end_date": end_date,
                "days_back": days_back
            }
            
            response = await self.client.post(
                url,
                params=params,
                headers=self._get_headers()
            )
            response.raise_for_status()
            data = response.json()
            return data
            
        except httpx.HTTPError as e:
            return {"error": f"Pest detection fetch failed: {str(e)}"}

    # ----------------------------------------------------------------

    async def get_soil_moisture_timeseries(self, plot_name: str) -> dict:
       
        today = datetime.now().strftime("%Y-%m-%d")
        cache_key = f"field_soil_moisture_{plot_name}"

        url = f"{FIELD_API_URL}/soil-moisture/{plot_name}"  
        headers = self._get_headers()

        try:          
            response = await self.client.post(url, headers=self._get_headers())
            response.raise_for_status()
            data = response.json()
            return data
        except httpx.HTTPError as e:
            return {"error": f"Failed to fetch field soil moisture: {str(e)}"}

    # ----------------------------------------------------------------

    async def get_evapotranspiration(self, plot_id: str) -> Dict[str, Any]:
        
        today = datetime.now().strftime("%Y-%m-%d")
        start_date = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d")
        cache_key = f"et_{plot_id}_{start_date}_{today}"

        url = f"{FIELD_API_URL}/plots/{plot_id}/compute-et/"
        try:
            url = f"{FIELD_API_URL}/plots/{plot_id}/compute-et/"
            body = {
                "plot_name": plot_id,
                "start_date": start_date,
                "end_date": today,
            }
            response = await self.client.post(
                url,
                json=body,
                headers=self._get_headers()
            )
            response.raise_for_status()
            data = response.json()
            return data

        except httpx.HTTPError as e:
            return {"error": f"ET fetch failed: {str(e)}"}
        
    # ----------------------------------------------------------------

    async def get_current_weather(self, plot_id: str, lat: float, lon: float) -> Dict[str, Any]:
      
        cache_key = f"current_weather_{plot_id}"
        try:
            url = f"{WEATHER_API_URL}/current-weather"
            params = {
                "plot_id": plot_id, 
                "lat": lat,
                "lon": lon, 
            }
            response = await self.client.get(
                url,
                params=params,
                headers=self._get_headers()
            )
            response.raise_for_status()
            data = response.json()
            return data

        except httpx.HTTPError as e:
            return {"error": f"Failed to fetch current weather: {str(e)}"}

    # ----------------------------------------------------------------
    async def get_weather_forecast(self, plot_id: str, lat: float, lon: float) -> Dict[str, Any]:
       
        cache_key = f"weather_forecast_{plot_id}"
        try:
            url = f"{WEATHER_API_URL}/forecast"
            params = {
                "plot_id": plot_id, 
                "lat": lat,
                "lon": lon
            }
            response = await self.client.get(
                url,
                params=params,
                headers=self._get_headers()
            )
            response.raise_for_status()
            data = response.json()
            return data
        except httpx.HTTPError as e:
            return {"error": f"Failed to fetch weather forecast: {str(e)}"}

    # ----------------------------------------------------------------
    async def get_field_analysis(self, plot_name: str, end_date: str=None, days_back: int=7) -> Dict[str, Any]:
       
        if end_date is None:
            end_date = datetime.now().strftime("%Y-%m-%d")

        cache_key = f"field_analysis_{plot_name}_{end_date}_{days_back}"

        try:
            base_url = os.getenv("FIELD_ANALYSIS_URL") or FIELD_API_URL or PLOT_API_URL
            url = f"{base_url}/analyze"

            params = {
                "plot_name": plot_name,
                "end_date": end_date,
                "days_back": days_back
            }

            response = await self.client.get(url, params=params, headers=self._get_headers())
       
            if response.status_code == 404:
                return {"error": f"Field analysis endpoint not found at {url}. Please check if the endpoint exists or if FIELD_ANALYSIS_URL environment variable needs to be set."}
            
            response.raise_for_status()

            data = response.json()

            field_data = None

            if isinstance(data, list):
                plot_data = [
                    item for item in data
                    if str(item.get("plot_name") or item.get("plot") or item.get("name")) == str(plot_name)
                ]

                if plot_data:
                    plot_data.sort(key=lambda x: x.get("date") or "", reverse=True)
                    field_data = plot_data[0]
            elif isinstance(data, dict):
                field_data = data

            if not field_data:
                return {"error": "No field analysis data found for this plot"}

            result = {
                "plot_name": plot_name,
                "overall_health": field_data.get("overall_health", 0),
                "health_status": field_data.get("health_status", "Unknown"),
                "statistics": {
                    "mean": field_data.get("statistics", {}).get("mean", 0)
                }
            }

            return result

        except httpx.HTTPStatusError as e:
            return {"error": f"HTTP {e.response.status_code}: Failed to fetch field analysis - {str(e)}"}
        except httpx.RequestError as e:
            return {"error": f"Request failed: {str(e)}"}
        except Exception as e:
            return {"error": f"Unexpected error: {str(e)}"}

    # ----------------------------------------------------------------
    async def close(self):
        """Close the HTTP client"""
        await self.client.aclose()

api_service: Optional[APIService] = None

def get_api_service(auth_token: Optional[str] = None) -> APIService:
    """Get or create API service instance"""
    global api_service
    if api_service is None or (auth_token and api_service.auth_token != auth_token):
        if api_service:
            import asyncio
            asyncio.create_task(api_service.close())
        api_service = APIService(auth_token=auth_token)
    return api_service