"""
Adeet AI — SSRF-Safe Image URL Detection & Streaming Vision Fetcher
Detects image URLs (including Supabase Storage signed/public URLs with query tokens),
enforces HTTPS + public-IP + redirect-hop SSRF validation, streams bounded bytes,
verifies raster image payloads through PIL, and never persists or logs signed tokens.
"""

import ipaddress
import io
import os
import re
import socket
import urllib.parse
from typing import Any, Dict, List, Optional, Set, Tuple

import requests

from core.file_extractor import (
    DEFAULT_MAX_ATTACHMENT_MB,
    _extract_image_bytes,
    _human_size,
    clamp_max_attachment_mb,
)

SUPPORTED_IMAGE_MIMES: Set[str] = {
    "image/jpeg",
    "image/jpg",
    "image/png",
    "image/webp",
    "image/gif",
    "image/bmp",
}
SUPPORTED_IMAGE_EXTS: Set[str] = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"}
SUPABASE_STORAGE_PATH_MARKERS = (
    "/storage/v1/object/sign/",
    "/storage/v1/object/public/",
    "/storage/v1/render/image/",
)

URL_CANDIDATE_RE = re.compile(r"https?://[^\s<>'\"()\[\]{}]+", re.IGNORECASE)
MAX_REDIRECTS = 3
CONNECT_TIMEOUT_SEC = 5.0
READ_TIMEOUT_SEC = 12.0
STREAM_CHUNK_BYTES = 64 * 1024
MAX_URLS_PER_MESSAGE = 5


def redact_signed_url(url: str) -> str:
    """Strips query strings, fragments, and credentials from a URL for safe display/logging."""
    try:
        parsed = urllib.parse.urlsplit((url or "").strip())
        host = parsed.hostname or ""
        port = f":{parsed.port}" if parsed.port else ""
        base = f"{parsed.scheme}://{host}{port}{parsed.path}"
        if parsed.query:
            return f"{base}?[REDACTED]"
        return base
    except Exception:
        return "[REDACTED_URL]"


def redact_signed_urls_in_text(text: str) -> str:
    """Redacts signed query tokens from image URLs before persisting chat text."""
    if not text:
        return text

    def _repl(match: re.Match) -> str:
        raw = match.group(0).rstrip(".,;:!?")
        tail = match.group(0)[len(raw):]
        if is_likely_image_url(raw):
            return redact_signed_url(raw) + tail
        return match.group(0)

    return URL_CANDIDATE_RE.sub(_repl, text)


def is_likely_image_url(url: str) -> bool:
    """
    Returns True when url looks like a direct image file URL OR a Supabase Storage signed/public object URL.
    Rejects ordinary webpage links without image indicators.
    """
    try:
        parsed = urllib.parse.urlsplit((url or "").strip())
    except Exception:
        return False

    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        return False

    path_lower = (parsed.path or "").lower()
    ext = os.path.splitext(path_lower)[1]
    if ext in SUPPORTED_IMAGE_EXTS:
        return True

    # Supabase Storage signed/public object endpoints (with or without extension in path)
    if any(marker in path_lower for marker in SUPABASE_STORAGE_PATH_MARKERS):
        return True

    host_lower = (parsed.hostname or "").lower()
    if host_lower.endswith(".supabase.co") and "/storage/v1/" in path_lower:
        return True

    return False


def extract_image_urls_from_text(text: str, limit: int = MAX_URLS_PER_MESSAGE) -> List[str]:
    """Extracts unique candidate image URLs from text, preserving exact query strings."""
    if not text:
        return []
    found: List[str] = []
    seen: Set[str] = set()
    for match in URL_CANDIDATE_RE.finditer(text):
        cand = match.group(0).rstrip(".,;:!?\"'")
        if cand in seen:
            continue
        if is_likely_image_url(cand):
            seen.add(cand)
            found.append(cand)
            if len(found) >= limit:
                break
    return found


def _is_ip_public(ip_str: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    if (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    ):
        return False
    # IPv4-mapped IPv6 addresses (e.g., ::ffff:127.0.0.1)
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        return _is_ip_public(str(ip.ipv4_mapped))
    return True


def validate_public_https_url(url: str) -> Tuple[bool, str]:
    """
    Strictly validates HTTPS, disables embedded credentials/non-HTTPS schemes,
    and ensures DNS resolves strictly to public non-private IP addresses (SSRF protection).
    """
    raw = (url or "").strip()
    if not raw:
        return False, "Empty URL."
    try:
        parsed = urllib.parse.urlsplit(raw)
    except Exception:
        return False, "Malformed URL."

    scheme = parsed.scheme.lower()
    if scheme != "https":
        if scheme == "http":
            return False, "Only secure HTTPS image URLs are allowed."
        return False, f"Unsupported URL scheme '{scheme}'. Only HTTPS is allowed."

    if parsed.username or parsed.password:
        return False, "URLs containing embedded credentials are not allowed."

    hostname = (parsed.hostname or "").strip().lower()
    if not hostname:
        return False, "Missing hostname in URL."

    if hostname in {"localhost", "localhost.localdomain", "metadata.google.internal"} or hostname.endswith(
        (".local", ".internal", ".localhost", ".lan", ".home")
    ):
        return False, "Local or internal hostnames are blocked for security."

    port = parsed.port or 443
    if port not in (443, 8443):
        return False, f"Port {port} is blocked for image URL fetching."

    # Direct IP literal check first
    try:
        ip_lit = ipaddress.ip_address(hostname)
        if not _is_ip_public(str(ip_lit)):
            return False, "Private, loopback, or metadata IP addresses are blocked."
    except ValueError:
        pass

    # DNS resolution check (all returned A/AAAA records must be public)
    try:
        addr_info = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except socket.gaierror:
        return False, f"Could not resolve image host '{hostname}'."
    except Exception as exc:
        return False, f"DNS validation error: {exc}"

    ips = {info[4][0] for info in addr_info if info and len(info) >= 5 and info[4]}
    if not ips:
        return False, f"No IP addresses resolved for '{hostname}'."

    for ip_str in ips:
        if not _is_ip_public(ip_str):
            return False, "Resolved address points to a private or reserved network and was blocked."

    return True, ""


def _filename_from_url(url: str, fallback_mime: str = "") -> str:
    try:
        path = urllib.parse.urlsplit(url).path or ""
        base = os.path.basename(path.rstrip("/")) or "remote_image"
    except Exception:
        base = "remote_image"
    if "." not in base:
        ext = ".png"
        if "jpeg" in fallback_mime or "jpg" in fallback_mime:
            ext = ".jpg"
        elif "webp" in fallback_mime:
            ext = ".webp"
        elif "gif" in fallback_mime:
            ext = ".gif"
        base += ext
    return base[:120]


def fetch_image_url_payload(
    url: str,
    max_mb: int = DEFAULT_MAX_ATTACHMENT_MB,
    session: Optional[Any] = None,
) -> Dict[str, Any]:
    """
    Safely fetches a validated HTTPS image URL in streaming chunks without modifying query tokens,
    follows at most 3 validated HTTPS redirects, verifies content type & byte limits, and decodes via PIL.
    """
    clamped_mb = clamp_max_attachment_mb(max_mb)
    max_bytes = clamped_mb * 1024 * 1024
    current_url = (url or "").strip()
    redacted = redact_signed_url(current_url)

    client = session if session is not None else requests

    resp = None
    try:
        for _hop in range(MAX_REDIRECTS + 1):
            ok, reason = validate_public_https_url(current_url)
            if not ok:
                return {
                    "status": "error",
                    "name": _filename_from_url(current_url),
                    "redacted_url": redacted,
                    "error": reason,
                }

            resp = client.get(
                current_url,
                stream=True,
                allow_redirects=False,
                verify=True,
                timeout=(CONNECT_TIMEOUT_SEC, READ_TIMEOUT_SEC),
                headers={
                    "User-Agent": "AdeetAI-ImageFetcher/1.0",
                    "Accept": "image/avif,image/webp,image/png,image/jpeg,image/gif,image/*;q=0.8,*/*;q=0.1",
                },
            )

            if resp.status_code in (301, 302, 303, 307, 308):
                loc = (resp.headers.get("Location") or "").strip()
                resp.close()
                resp = None
                if not loc:
                    return {
                        "status": "error",
                        "name": _filename_from_url(current_url),
                        "redacted_url": redacted,
                        "error": "Redirect response missing target Location.",
                    }
                next_url = urllib.parse.urljoin(current_url, loc)
                if next_url == current_url:
                    return {
                        "status": "error",
                        "name": _filename_from_url(current_url),
                        "redacted_url": redacted,
                        "error": "Redirect loop detected.",
                    }
                current_url = next_url
                continue
            break
        else:
            return {
                "status": "error",
                "name": _filename_from_url(current_url),
                "redacted_url": redacted,
                "error": "Too many redirects while fetching image.",
            }

        if resp is None:
            return {"status": "error", "name": _filename_from_url(current_url), "redacted_url": redacted, "error": "No response from remote server."}

        if resp.status_code in (400, 401, 403):
            return {
                "status": "error",
                "name": _filename_from_url(current_url),
                "redacted_url": redacted,
                "error": f"Image URL is expired, invalid, or unauthorized (HTTP {resp.status_code}).",
            }
        if resp.status_code == 404:
            return {
                "status": "error",
                "name": _filename_from_url(current_url),
                "redacted_url": redacted,
                "error": "Image was not found at this URL (HTTP 404).",
            }
        if resp.status_code >= 400:
            return {
                "status": "error",
                "name": _filename_from_url(current_url),
                "redacted_url": redacted,
                "error": f"Remote server returned HTTP {resp.status_code}.",
            }

        content_type = (resp.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        # Reject HTML, JSON, SVG/XML, and non-image responses before downloading payload
        if content_type == "image/svg+xml" or (
            content_type and not content_type.startswith("image/") and content_type != "application/octet-stream"
        ):
            return {
                "status": "error",
                "name": _filename_from_url(current_url, content_type),
                "redacted_url": redacted,
                "error": f"URL does not return a supported raster image (Content-Type: {content_type}).",
            }
        if content_type and content_type.startswith("image/") and content_type not in SUPPORTED_IMAGE_MIMES:
            return {
                "status": "error",
                "name": _filename_from_url(current_url, content_type),
                "redacted_url": redacted,
                "error": f"Unsupported image format '{content_type}'. Supported: JPG, PNG, WEBP, GIF, BMP.",
            }

        content_len_hdr = resp.headers.get("Content-Length")
        if content_len_hdr:
            try:
                declared_size = int(content_len_hdr)
                if declared_size > max_bytes:
                    return {
                        "status": "error",
                        "too_large": True,
                        "name": _filename_from_url(current_url, content_type),
                        "redacted_url": redacted,
                        "error": f"Remote image exceeds the {clamped_mb} MB limit ({_human_size(declared_size)}).",
                    }
            except ValueError:
                pass

        buf = io.BytesIO()
        total = 0
        try:
            for chunk in resp.iter_content(chunk_size=STREAM_CHUNK_BYTES):
                if not chunk:
                    continue
                total += len(chunk)
                if total > max_bytes:
                    return {
                        "status": "error",
                        "too_large": True,
                        "name": _filename_from_url(current_url, content_type),
                        "redacted_url": redacted,
                        "error": f"Remote image exceeded the {clamped_mb} MB size limit during download.",
                    }
                buf.write(chunk)
            raw = buf.getvalue()
        finally:
            buf.close()

        if not raw:
            return {
                "status": "error",
                "name": _filename_from_url(current_url, content_type),
                "redacted_url": redacted,
                "error": "Downloaded image payload was empty.",
            }

        safe_name = _filename_from_url(current_url, content_type)
        try:
            decoded = _extract_image_bytes(raw, safe_name, content_type or "image/png")
        except Exception as img_exc:
            return {
                "status": "error",
                "name": safe_name,
                "redacted_url": redacted,
                "error": f"URL content is not a valid raster image ({img_exc}).",
            }

        meta = decoded.get("meta") or {}
        try:
            meta["source_host"] = urllib.parse.urlsplit(current_url).hostname or ""
        except Exception:
            pass

        return {
            "status": "success",
            "name": safe_name,
            "kind": "image",
            "mime_type": decoded["image"]["mime_type"],
            "size": total,
            "size_label": _human_size(total),
            "truncated": False,
            "content": "",
            "preview_text": f"Image {meta.get('format', '')} ({meta.get('width')}x{meta.get('height')}) from {meta.get('source_host', 'URL')}",
            "image": decoded["image"],
            "meta": meta,
            "redacted_url": redacted,
        }
    except requests.exceptions.Timeout:
        return {
            "status": "error",
            "name": _filename_from_url(current_url),
            "redacted_url": redacted,
            "error": "Timed out fetching image URL.",
        }
    except requests.exceptions.SSLError:
        return {
            "status": "error",
            "name": _filename_from_url(current_url),
            "redacted_url": redacted,
            "error": "TLS/SSL certificate validation failed for image URL.",
        }
    except Exception as exc:
        return {
            "status": "error",
            "name": _filename_from_url(current_url),
            "redacted_url": redacted,
            "error": f"Failed to fetch image URL: {type(exc).__name__}",
        }
    finally:
        if resp is not None:
            try:
                resp.close()
            except Exception:
                pass
