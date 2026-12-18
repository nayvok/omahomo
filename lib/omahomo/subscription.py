import hashlib
import http.client
import socket
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request

from .config import detect_format, proxy_names, sanitize_proxy_names, validate_proxy_names
from .util import decode_b64_text, is_local_host, now_ts, parse_userinfo

MAX_BODY = 8 * 1024 * 1024
MAX_URL_LENGTH = 4096
MIHOMO_USER_AGENT = "mihomo/1.19.34"
LINK_USER_AGENT = "v2rayN/6.31"
USER_AGENT = MIHOMO_USER_AGENT


class SubscriptionError(RuntimeError):
    pass


def _remote_addresses(host, port):
    """Resolve a public subscription host to validated socket addresses.

    ``is_local_host`` only sees the literal URL host. A public-looking name
    can still resolve to loopback, a private network or a link-local address
    (including DNS rebinding), so every resolved address is checked before a
    socket connects to it. The checked sockaddr is then used directly instead
    of resolving the name a second time.
    """
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        raise SubscriptionError("subscription host could not be resolved") from None
    addresses = []
    for family, socktype, proto, _canonname, sockaddr in infos:
        if not sockaddr or is_local_host(sockaddr[0]):
            raise SubscriptionError("subscription host resolves to a local address")
        addresses.append((family, socktype, proto, sockaddr))
    if not addresses:
        raise SubscriptionError("subscription host could not be resolved")
    return addresses


class _CheckedHTTPSConnection(http.client.HTTPSConnection):
    """HTTPS connection that checks/pins the address it actually dials."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._create_connection = self._create_checked_connection
        self._pinned_tunnel_host = ""

    def _tunnel(self):
        pinned = self._pinned_tunnel_host
        if not pinned:
            raise SubscriptionError("subscription proxy target was not validated")
        original_host = self._tunnel_host
        original_headers = self._tunnel_headers
        authority_host = "[%s]" % pinned if ":" in pinned else pinned
        headers = {
            key: value
            for key, value in original_headers.items()
            if key.lower() != "host"
        }
        headers["Host"] = "%s:%d" % (authority_host, self._tunnel_port)
        self._tunnel_host = pinned
        self._tunnel_headers = headers
        try:
            super()._tunnel()
        finally:
            self._tunnel_host = original_host
            self._tunnel_headers = original_headers

    def _create_checked_connection(self, address, timeout, source_address):
        host, port = address
        if self._tunnel_host:
            # The local proxy resolves the CONNECT target itself. Validate the
            # target here and send the proxy a checked IP address, so its own
            # resolver cannot turn the request toward a local address. The
            # original hostname stays in _tunnel_host for TLS SNI and certificate
            # verification after the tunnel is open.
            addresses = _remote_addresses(self._tunnel_host, self._tunnel_port or port)
            self._pinned_tunnel_host = addresses[0][3][0]
            return socket.create_connection(address, timeout, source_address)
        addresses = _remote_addresses(host, port)
        last_error = None
        for family, socktype, proto, sockaddr in addresses:
            sock = socket.socket(family, socktype, proto)
            try:
                if timeout is not socket._GLOBAL_DEFAULT_TIMEOUT:
                    sock.settimeout(timeout)
                if source_address:
                    sock.bind(source_address)
                sock.connect(sockaddr)
                return sock
            except OSError as exc:
                last_error = exc
                sock.close()
        if last_error is not None:
            raise last_error
        raise OSError("no address to connect")


class _CheckedHTTPSHandler(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(_CheckedHTTPSConnection, req, context=self._context)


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
    if not isinstance(url, str) or not url:
        raise SubscriptionError("subscription url must be https")
    if len(url) > MAX_URL_LENGTH:
        raise SubscriptionError("subscription url is too long")
    if any(ord(char) <= 0x20 or ord(char) == 0x7F for char in url):
        raise SubscriptionError("subscription url contains whitespace or control characters")
    try:
        parsed = urllib.parse.urlparse(url)
    except ValueError:
        raise SubscriptionError("subscription url is invalid") from None
    if parsed.scheme != "https" or not parsed.netloc:
        raise SubscriptionError("subscription url must be https")
    if parsed.username or parsed.password:
        raise SubscriptionError("subscription url must not embed credentials")
    try:
        host = parsed.hostname
        parsed.port
    except ValueError:
        raise SubscriptionError("subscription url is invalid") from None
    if not host:
        raise SubscriptionError("subscription url is invalid")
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
    try:
        request = urllib.request.Request(url, headers=headers)
    except (ValueError, UnicodeError):
        raise SubscriptionError("subscription url is invalid") from None
    context = ssl.create_default_context()
    handlers = [_CheckedHTTPSHandler(context=context), _SafeRedirects()]
    port = _proxy_port(via_proxy)
    if port:
        proxy = "http://127.0.0.1:%d" % port
        handlers.insert(
            0, urllib.request.ProxyHandler({"http": proxy, "https": proxy})
        )
    else:
        # urllib otherwise installs ProxyHandler(getproxies()) and silently
        # sends the subscription (and any token in it) through an inherited
        # proxy. The profile's use_proxy option is the only proxy switch.
        handlers.append(urllib.request.ProxyHandler({}))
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
    except (ValueError, http.client.HTTPException):
        # Do not echo the URL (which often carries a subscription token) or a
        # server-controlled response line back into an error string.
        raise SubscriptionError("subscription fetch failed: invalid url or response") from None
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
