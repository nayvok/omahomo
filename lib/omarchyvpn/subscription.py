import base64
import hashlib
import ssl
import urllib.error
import urllib.parse
import urllib.request

from . import paths
from .config import detect_format, count_proxies
from .util import atomic_write, decode_b64_text, now_ts, parse_userinfo

MAX_BODY = 8 * 1024 * 1024
USER_AGENT = "mihomo/1.19.34"


class SubscriptionError(RuntimeError):
    pass


def _validate_url(url):
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise SubscriptionError("subscription url must be http(s)")
    if parsed.username or parsed.password:
        raise SubscriptionError("subscription url must not embed credentials")
    return url


def fetch(url, timeout=30, attempts=2):
    last = None
    for attempt in range(attempts):
        try:
            return _fetch_once(url, timeout)
        except SubscriptionError as exc:
            last = exc
            if attempt + 1 < attempts:
                import time
                time.sleep(1.0)
    raise last


def _fetch_once(url, timeout=30):
    _validate_url(url)
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "*/*",
            "Accept-Encoding": "identity",
        },
    )
    context = ssl.create_default_context()
    try:
        with urllib.request.urlopen(request, timeout=timeout, context=context) as response:
            headers = {key.lower(): value for key, value in response.headers.items()}
            raw = response.read(MAX_BODY + 1)
            final_url = response.geturl()
    except urllib.error.HTTPError as exc:
        raise SubscriptionError("subscription returned HTTP %s" % exc.code) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise SubscriptionError("subscription fetch failed: %s" % exc) from exc
    if len(raw) > MAX_BODY:
        raise SubscriptionError("subscription is larger than 8 MiB")
    try:
        body = raw.decode("utf-8")
    except UnicodeDecodeError:
        body = raw.decode("utf-8", errors="replace")
    return body, headers, final_url


def metadata(headers, body):
    provider = ""
    title = headers.get("profile-title", "")
    if title:
        if title.lower().startswith("base64:"):
            provider = decode_b64_text(title.split(":", 1)[1])
        else:
            provider = title
    provider = (provider or "").strip()[:80]
    if not provider:
        provider = "VPN"
    interval = 6
    try:
        interval = int(headers.get("profile-update-interval", "6"))
    except ValueError:
        pass
    interval = max(1, min(24, interval))
    userinfo = parse_userinfo(headers.get("subscription-userinfo", ""))
    return {
        "provider": provider,
        "interval_hours": interval,
        "userinfo": userinfo,
        "format": detect_format(body),
        "node_count": count_proxies(body),
        "sha256": hashlib.sha256(body.encode("utf-8")).hexdigest(),
        "fetched_at": now_ts(),
    }


def store(body):
    paths.ensure_dirs()
    atomic_write(paths.source_file(), body, 0o600)
