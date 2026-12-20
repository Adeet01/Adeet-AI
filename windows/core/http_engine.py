"""
Unrestricted HTTP & API Fetcher Hooks
Asynchronous & Synchronous request matrix supporting GET, POST, PUT, DELETE, PATCH
with custom headers, query params, payloads, automated JSON/text parsing, and zero CORS restrictions.
"""

import json
import time
import asyncio
from typing import Dict, Any, Optional

try:
    import httpx
except ImportError:
    httpx = None

try:
    import aiohttp
except ImportError:
    aiohttp = None


class HTTPRequestEngine:
    def __init__(self):
        self.default_headers = {
            "User-Agent": "Adeet-AI-Engine/15.0 (Windows NT 10.0; Win64; x64) Unrestricted-Client",
            "Accept": "*/*",
            "Accept-Encoding": "gzip, deflate, br",
            "Connection": "keep-alive"
        }

    def request(
        self,
        method: str,
        url: str,
        params: Optional[Dict[str, Any]] = None,
        data: Optional[Any] = None,
        json_data: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
        timeout: float = 20.0,
        follow_redirects: bool = True
    ) -> Dict[str, Any]:
        """
        Synchronous unrestricted HTTP execution.
        """
        if not url.startswith(("http://", "https://")):
            url = "https://" + url

        req_headers = dict(self.default_headers)
        if headers:
            req_headers.update(headers)

        start = time.time()
        try:
            with httpx.Client(
                headers=req_headers,
                follow_redirects=follow_redirects,
                timeout=timeout,
                verify=False
            ) as client:
                resp = client.request(
                    method=method.upper(),
                    url=url,
                    params=params,
                    data=data,
                    json=json_data
                )
                elapsed_ms = int((time.time() - start) * 1000)

                # Try parsing JSON if applicable
                is_json = False
                json_body = None
                try:
                    json_body = resp.json()
                    is_json = True
                except Exception:
                    pass

                return {
                    "status": "success",
                    "status_code": resp.status_code,
                    "url": str(resp.url),
                    "headers": dict(resp.headers),
                    "is_json": is_json,
                    "data": json_body if is_json else resp.text[:20000],
                    "content_length": len(resp.content),
                    "elapsed_ms": elapsed_ms
                }
        except Exception as e:
            return {
                "status": "error",
                "method": method.upper(),
                "url": url,
                "error": str(e),
                "elapsed_ms": int((time.time() - start) * 1000)
            }

    async def async_request(
        self,
        method: str,
        url: str,
        params: Optional[Dict[str, Any]] = None,
        json_data: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
        timeout: float = 20.0
    ) -> Dict[str, Any]:
        """
        Async non-blocking HTTP request via aiohttp or httpx.AsyncClient.
        """
        if not url.startswith(("http://", "https://")):
            url = "https://" + url

        req_headers = dict(self.default_headers)
        if headers:
            req_headers.update(headers)

        start = time.time()
        try:
            async with httpx.AsyncClient(
                headers=req_headers,
                follow_redirects=True,
                timeout=timeout,
                verify=False
            ) as client:
                resp = await client.request(
                    method=method.upper(),
                    url=url,
                    params=params,
                    json=json_data
                )
                elapsed_ms = int((time.time() - start) * 1000)

                is_json = False
                json_body = None
                try:
                    json_body = resp.json()
                    is_json = True
                except Exception:
                    pass

                return {
                    "status": "success",
                    "status_code": resp.status_code,
                    "url": str(resp.url),
                    "is_json": is_json,
                    "data": json_body if is_json else resp.text[:20000],
                    "elapsed_ms": elapsed_ms
                }
        except Exception as e:
            return {
                "status": "error",
                "method": method.upper(),
                "url": url,
                "error": str(e),
                "elapsed_ms": int((time.time() - start) * 1000)
            }
