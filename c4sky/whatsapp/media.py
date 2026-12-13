"""Bounded HTTPS media downloads pinned to approved public addresses."""

import hashlib
import ipaddress
import re
import socket
import ssl
from urllib.parse import unquote, urlsplit

from c4sky.whatsapp.errors import ProviderError

DEFAULT_HOSTS = "api.wapilot.net\n2b7da87de71c61706faea62e3600511f.r2.cloudflarestorage.com"
IMAGE_TYPES = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/gif": ".gif"}
VOICE_TYPES = {"audio/mpeg": ".mp3", "audio/mp3": ".mp3", "audio/ogg": ".ogg", "audio/opus": ".ogg",
	"audio/mp4": ".m4a", "audio/x-m4a": ".m4a", "audio/aac": ".aac", "audio/wav": ".wav", "audio/x-wav": ".wav"}


def allowed_hosts(value):
	hosts = set()
	for host in re.split(r"[\s,]+", value or ""):
		if not host:
			continue
		if not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?", host) or "." not in host:
			raise ValueError("Use exact media hostnames without URLs or wildcards")
		hosts.add(host.lower())
	return hosts


def describe_media(message):
	media = message.get("media")
	if not media and message.get("hasMedia") not in (True, 1, "true", "True", "1"):
		return None
	if not isinstance(media, dict):
		return {"kind": "unsupported"}
	mime = media.get("mimetype")
	mime = mime.split(";", 1)[0].strip().lower() if isinstance(mime, str) else ""
	if not re.fullmatch(r"[a-z0-9!#$&^_.+-]+/[a-z0-9!#$&^_.+-]+", mime):
		return {"kind": "unsupported"}
	kind = "image" if mime.startswith("image/") else "voice" if mime.startswith("audio/") else "file"
	url = media.get("url")
	filename = media.get("filename")
	return {"kind": kind, "mimetype": mime, "url": url if isinstance(url, str) and len(url) <= 8192 else None,
		"filename": filename if isinstance(filename, str) else None}


def media_limit(kind, configured_mb):
	limit = min(max(int(configured_mb or 20), 1), 50)
	return min(limit, {"image": 10, "voice": 16, "file": 50}.get(kind, 0)) * 1024 * 1024


def safe_filename(filename, mime, kind):
	value = (filename or "").replace("\\", "/").rsplit("/", 1)[-1]
	value = "".join(char for char in value if char.isprintable() and char not in '\r\n"')[:120].strip(" .")
	if kind == "voice" and value and not value.lower().endswith((".mp3", ".ogg", ".opus", ".m4a", ".mp4", ".aac", ".wav")):
		value = value.rsplit(".", 1)[0] + VOICE_TYPES.get(mime, ".ogg")
	return value or ("reply" + (IMAGE_TYPES.get(mime) or VOICE_TYPES.get(mime) or ".bin"))


def _download(url, hosts, limit):
	import urllib3

	try:
		parsed = urlsplit(url or "")
		host = (parsed.hostname or "").lower()
		if (parsed.scheme != "https" or parsed.username or parsed.password or parsed.port not in (None, 443)
			or parsed.fragment or host not in hosts):
			raise ProviderError("MEDIA_URL_NOT_ALLOWED")
		addresses = {item[4][0] for item in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)}
		if not addresses or any(not ipaddress.ip_address(address).is_global for address in addresses):
			raise ProviderError("MEDIA_ADDRESS_NOT_ALLOWED")
	except ProviderError:
		raise
	except Exception:
		raise ProviderError("MEDIA_DOWNLOAD_UNAVAILABLE") from None
	# Connect to the checked IP, preserving TLS hostname validation and SNI.
	# No proxy, redirect, cookie or API-token forwarding is used for this request.
	pool = urllib3.HTTPSConnectionPool(sorted(addresses)[0], port=443, server_hostname=host,
		assert_hostname=host, ssl_context=ssl.create_default_context(), maxsize=1)
	response = None
	try:
		path = parsed.path or "/"
		if parsed.query:
			path += "?" + parsed.query
		response = pool.request("GET", path, headers={"Host": host, "Accept-Encoding": "identity"},
			timeout=urllib3.Timeout(connect=10, read=20), retries=False, redirect=False, preload_content=False,
			assert_same_host=False)
		if response.status != 200:
			raise ProviderError("MEDIA_DOWNLOAD_UNAVAILABLE")
		if response.headers.get("Content-Encoding", "identity").lower() not in ("identity", ""):
			raise ProviderError("MEDIA_ENCODING_UNSUPPORTED")
		length = response.headers.get("Content-Length")
		if length and int(length) > limit:
			raise ProviderError("MEDIA_TOO_LARGE")
		chunks, size = [], 0
		for chunk in response.stream(65536, decode_content=False):
			size += len(chunk)
			if size > limit:
				raise ProviderError("MEDIA_TOO_LARGE")
			chunks.append(chunk)
		if not size:
			raise ProviderError("MEDIA_EMPTY")
		return b"".join(chunks)
	except ProviderError:
		raise
	except Exception:
		raise ProviderError("MEDIA_DOWNLOAD_UNAVAILABLE") from None
	finally:
		if response:
			response.close()
		pool.close()


def fetch_media(descriptor, settings):
	kind, mime = descriptor.get("kind"), descriptor.get("mimetype")
	if kind not in ("image", "voice", "file") or not descriptor.get("url"):
		raise ProviderError("MEDIA_FORMAT_UNSUPPORTED")
	if kind == "image" and mime not in IMAGE_TYPES or kind == "voice" and mime not in VOICE_TYPES:
		raise ProviderError("MEDIA_FORMAT_UNSUPPORTED")
	limit = media_limit(kind, settings.get("media_max_mb") or 20)
	data = _download(descriptor["url"], allowed_hosts(settings.get("media_download_hosts") or DEFAULT_HOSTS), limit)
	digest = hashlib.sha256(data).hexdigest()
	if descriptor.get("sha256") and descriptor["sha256"] != digest:
		raise ProviderError("MEDIA_CONTENT_CHANGED")
	descriptor["sha256"] = digest
	filename = descriptor.get("filename") or unquote(urlsplit(descriptor["url"]).path).rsplit("/", 1)[-1]
	return {"kind": kind, "mimetype": mime, "filename": safe_filename(filename, mime, kind), "data": data}
