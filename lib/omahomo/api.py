import http.client
import json
import socket
import urllib.parse


MAX_RESPONSE = 16 * 1024 * 1024


class ApiError(RuntimeError):
    def __init__(self, message, status=0, body=""):
        self.status = status
        self.body = body
        super().__init__(message)


class UnixHTTPConnection(http.client.HTTPConnection):
    def __init__(self, socket_path, timeout=5.0):
        super().__init__("localhost", timeout=timeout)
        self.socket_path = socket_path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.socket_path)


class Api:
    def __init__(self, socket_path, secret, timeout=5.0):
        self.socket_path = str(socket_path)
        self.secret = secret or ""
        self.timeout = timeout

    def _request(self, method, path, body=None):
        payload = None
        headers = {"Accept": "application/json"}
        if self.secret:
            headers["Authorization"] = "Bearer " + self.secret
        if body is not None:
            payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        conn = UnixHTTPConnection(self.socket_path, timeout=self.timeout)
        try:
            conn.request(method, path, body=payload, headers=headers)
            response = conn.getresponse()
            raw = response.read(MAX_RESPONSE + 1)
        except (OSError, socket.timeout, http.client.HTTPException) as exc:
            raise ApiError("controller unavailable: %s" % exc) from exc
        finally:
            try:
                conn.close()
            except Exception:
                pass
        if len(raw) > MAX_RESPONSE:
            raise ApiError("controller response is too large")
        text = raw.decode("utf-8", errors="replace")
        if response.status >= 400:
            raise ApiError("controller returned HTTP %s" % response.status, response.status, text[:500])
        if not text:
            return None
        try:
            return json.loads(text)
        except ValueError as exc:
            raise ApiError("controller returned invalid json") from exc

    def is_up(self):
        try:
            self._request("GET", "/version")
            return True
        except ApiError:
            return False

    def version(self):
        return self._request("GET", "/version") or {}

    def configs(self):
        return self._request("GET", "/configs") or {}

    def proxies(self):
        return self._request("GET", "/proxies") or {}

    def proxy(self, name):
        return self._request("GET", "/proxies/" + urllib.parse.quote(name, safe="")) or {}

    def select(self, group, name):
        self._request(
            "PUT",
            "/proxies/" + urllib.parse.quote(group, safe=""),
            {"name": name},
        )

    def patch_configs(self, payload):
        self._request("PATCH", "/configs", payload)

    def reload(self, path):
        self._request("PUT", "/configs?force=true", {"path": str(path), "payload": ""})

    def group_delay(self, group, url="https://www.gstatic.com/generate_204", timeout=3000):
        query = urllib.parse.urlencode({"url": url, "timeout": int(timeout)})
        path = "/group/%s/delay?%s" % (urllib.parse.quote(group, safe=""), query)
        return self._request("GET", path) or {}

    def node_delay(self, name, url="https://www.gstatic.com/generate_204", timeout=3000):
        query = urllib.parse.urlencode({"url": url, "timeout": int(timeout)})
        path = "/proxies/%s/delay?%s" % (urllib.parse.quote(name, safe=""), query)
        return self._request("GET", path) or {}

    def update_rule_provider(self, name):
        path = "/providers/rules/%s" % urllib.parse.quote(str(name or ""), safe="")
        return self._request("PUT", path)

    def connections(self):
        return self._request("GET", "/connections") or {}

    def close_connections(self):
        """Close every established connection, e.g. when the listener stops."""
        self._request("DELETE", "/connections")

    def dns_query(self, name, record_type="A"):
        query = urllib.parse.urlencode({"name": str(name), "type": str(record_type)})
        return self._request("GET", "/dns/query?" + query) or {}

    def flush_dns(self):
        """Clear both mihomo caches. Returns True when both requests succeed."""
        self._request("POST", "/cache/dns/flush")
        self._request("POST", "/cache/fakeip/flush")
        return True
