import hashlib
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request

from .config import detect_format, proxy_names, sanitize_proxy_names, validate_proxy_names
from .util import decode_b64_text, is_local_host, now_ts, parse_userinfo

MAX_BODY = 8 * 1024 * 1024
MIHOMO_USER_AGENT = "mihomo/1.19.34"
LINK_USER_AGENT = "v2rayN/6.31"
USER_AGENT = MIHOMO_USER_AGENT


class SubscriptionError(RuntimeError):
    pass


class _SafeRedirects(urllib.request.HTTPRedirectHandler):
    """Refuse a redirect before the request is sent to its target.

    A subscription URL usually carries a token, so the first request is
    HTTPS-only. Checking only the final URL would still send the follow-up
    request to an HTTP or local address.
    """

    max_redirections = 5

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        checked = _validate_url(newurl)
        host = urllib.parse.urlsplit(checked).hostname
        if is_local_host(host):
            raise SubscriptionError("subscription redirected to a local address")
        return super().redirect_request(req, fp, code, msg, headers, checked)


def _validate_url(url):
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or not parsed.netloc:
        raise SubscriptionError("subscription url must be https")
    if parsed.username or parsed.password:
        raise SubscriptionError("subscription url must not embed credentials")
    return url


def _validate_remote(url):
    _validate_url(url)
    if is_local_host(urllib.parse.urlparse(url).hostname):
        raise SubscriptionError("subscription url must not be local")
    return url


def fetch(
    url,
    timeout=30,
    attempts=2,
    etag="",
    last_modified="",
    via_proxy=None,
    user_agent=None,
):
    _validate_remote(url)
    last = None
    for attempt in range(attempts):
        try:
            return _fetch_once(
                url,
                timeout,
                etag=etag,
                last_modified=last_modified,
                via_proxy=via_proxy,
                user_agent=user_agent,
            )
        except SubscriptionError as exc:
            last = exc
            if attempt + 1 < attempts:
                time.sleep(1.0)
    raise last


def _proxy_port(value):
    if value in (None, "", 0, "0", False):
        return 0
    try:
        port = int(value)
    except (TypeError, ValueError):
        raise SubscriptionError("subscription proxy port is invalid") from None
    if port < 1 or port > 65535:
        raise SubscriptionError("subscription proxy port is invalid")
    return port


def _fetch_once(url, timeout=30, etag="", last_modified="", via_proxy=None, user_agent=None):
    _validate_remote(url)
    deadline = time.monotonic() + max(1.0, float(timeout))
    headers = {
        "User-Agent": str(user_agent or USER_AGENT)[:128],
        "Accept": "*/*",
        "Accept-Encoding": "identity",
    }
    if etag:
        headers["If-None-Match"] = str(etag)[:512]
    if last_modified:
        headers["If-Modified-Since"] = str(last_modified)[:128]
    request = urllib.request.Request(url, headers=headers)
    context = ssl.create_default_context()
    handlers = [urllib.request.HTTPSHandler(context=context), _SafeRedirects()]
    port = _proxy_port(via_proxy)
    if port:
        proxy = "http://127.0.0.1:%d" % port
        handlers.insert(
            0, urllib.request.ProxyHandler({"http": proxy, "https": proxy})
        )
    opener = urllib.request.build_opener(*handlers)
    try:
        with opener.open(
            request, timeout=min(30.0, max(1.0, float(timeout)))
        ) as response:
            response_headers = {
                key.lower(): value for key, value in response.headers.items()
            }
            chunks = []
            total = 0
            while total <= MAX_BODY:
                if time.monotonic() >= deadline:
                    raise SubscriptionError("subscription fetch timed out")
                chunk = response.read1(min(65536, MAX_BODY + 1 - total))
                if not chunk:
                    break
                chunks.append(chunk)
                total += len(chunk)
            raw = b"".join(chunks)
            final_url = response.geturl()
    except urllib.error.HTTPError as exc:
        if exc.code == 304:
            return None, {key.lower(): value for key, value in exc.headers.items()}, exc.geturl()
        raise SubscriptionError("subscription returned HTTP %s" % exc.code) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise SubscriptionError("subscription fetch failed: %s" % exc) from exc
    if len(raw) > MAX_BODY:
        raise SubscriptionError("subscription is larger than 8 MiB")
    parsed_final = urllib.parse.urlparse(final_url)
    if parsed_final.scheme != "https" or not parsed_final.netloc:
        raise SubscriptionError("subscription redirected to an unsupported url")
    try:
        body = raw.decode("utf-8")
    except UnicodeDecodeError:
        body = raw.decode("utf-8", errors="replace")
    return body.lstrip("\ufeff"), response_headers, final_url


def metadata(headers, body):
    body, _ = sanitize_proxy_names(body)
    provider = ""
    title = str(headers.get("profile-title", "") or "")[:4096]
    if title:
        if title.lower().startswith("base64:"):
            provider = decode_b64_text(title.split(":", 1)[1])
        else:
            provider = title
    provider = "".join(
        " " if ord(char) < 32 or 127 <= ord(char) <= 159 else char
        for char in (provider or "")
    )
    provider = " ".join(provider.split())[:80]
    if not provider:
        provider = "VPN"
    interval = 6
    raw_interval = headers.get("profile-update-interval")
    if raw_interval is not None:
        try:
            candidate = int(str(raw_interval).strip())
        except (TypeError, ValueError):
            candidate = 0
        if 1 <= candidate <= 168:
            interval = candidate
    homepage = ""
    raw_home = str(headers.get("profile-web-page-url", "") or "").strip()
    if raw_home:
        parsed = urllib.parse.urlsplit(raw_home)
        if (
            parsed.scheme in ("http", "https")
            and parsed.netloc
            and not parsed.username
            and not parsed.password
        ):
            homepage = raw_home[:2048]
    userinfo = parse_userinfo(headers.get("subscription-userinfo", ""))
    names = proxy_names(body)
    try:
        validate_proxy_names(names)
    except ValueError as exc:
        raise SubscriptionError(str(exc)) from exc
    return {
        "provider": provider,
        "interval_hours": interval,
        "homepage": homepage,
        "etag": str(headers.get("etag", "") or "")[:512],
        "last_modified": str(headers.get("last-modified", "") or "")[:128],
        "userinfo": userinfo,
        "format": detect_format(body),
        "node_count": len(names),
        "sha256": hashlib.sha256(body.encode("utf-8")).hexdigest(),
        "fetched_at": now_ts(),
    }
