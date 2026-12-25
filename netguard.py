"""Fetch a public web page without letting it reach anything on your own network.

The address is checked at the moment of connecting, on the very IP connected to,
so neither a redirect nor a DNS answer that changes between check and use can
reach anything private.
"""

import ipaddress
import socket
import ssl
import time
import zlib
from dataclasses import dataclass, field
from urllib.parse import quote, urljoin, urlsplit

import certifi
import httpcore

AGENT = "lead-finder/1.0"
# Public-looking IPv6 ranges that can carry a private IPv4 address inside them.
_TUNNELS = [ipaddress.ip_network(n) for n in ("64:ff9b::/96", "64:ff9b:1::/48", "2002::/16", "2001::/32")]


class Blocked(Exception):
    """The address isn't one we'll open. The message is safe to show."""


class FetchError(Exception):
    """The site didn't answer properly. The message is safe to show."""


class BadCertificate(FetchError):
    pass


def is_public(ip: str) -> bool:
    addr = ipaddress.ip_address(ip.split("%")[0])
    if addr.version == 6:
        if addr.ipv4_mapped:
            addr = addr.ipv4_mapped
        elif any(addr in net for net in _TUNNELS):
            return False
    return addr.is_global and not addr.is_multicast and not addr.is_reserved


class _GuardedBackend(httpcore.SyncBackend):
    def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        try:
            found = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        except (OSError, UnicodeError) as exc:
            raise httpcore.ConnectError("name not found") from exc
        ips = list(dict.fromkeys(info[4][0] for info in found))
        if not ips or not all(is_public(ip) for ip in ips):
            raise Blocked("That address isn't a public website.")
        return super().connect_tcp(ips[0], port, timeout, local_address, socket_options)


@dataclass
class Fetched:
    url: str
    status: int
    headers: dict = field(default_factory=dict)
    body: bytes = b""
    elapsed: float = 0.0


def clean_url(url: str) -> str:
    url = url.strip()
    if "://" not in url:
        url = "https://" + url
    try:
        parts = urlsplit(url)
        host, port = parts.hostname or "", parts.port
        host = host.encode("idna").decode()
    except (ValueError, UnicodeError):
        raise Blocked("That doesn't look like a website address.") from None
    if parts.scheme not in ("http", "https") or "." not in host or ":" in host or parts.username or parts.password:
        raise Blocked("That doesn't look like a website address.")
    if port not in (None, 80, 443):
        raise Blocked("Only standard web addresses are supported.")
    keep = "/%:@!$&'()*+,;=~?"  # already-encoded parts stay as they are
    return parts._replace(netloc=host, fragment="", path=quote(parts.path, safe=keep),
                          query=quote(parts.query, safe=keep)).geturl()


def _read(response, headers: dict, cap: int, deadline: float) -> bytes:
    unzip = zlib.decompressobj(47) if headers.get("content-encoding") in ("gzip", "deflate") else None
    out = bytearray()
    for chunk in response.iter_stream():
        if time.monotonic() > deadline:
            raise FetchError("The site took too long to respond.")
        out += unzip.decompress(chunk, cap - len(out) + 1) if unzip else chunk
        if len(out) >= cap:
            break
    return bytes(out[:cap])


def get(url: str, *, cap: int = 1_500_000, seconds: float = 20, verify: bool = True) -> Fetched:
    """GET with redirects, a size cap and an overall deadline."""
    start = time.monotonic()
    deadline = start + seconds
    context = ssl.create_default_context(cafile=certifi.where())
    if not verify:  # only to look at a site whose certificate is already known to be broken
        context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
    with httpcore.ConnectionPool(ssl_context=context, network_backend=_GuardedBackend()) as pool:
        for _ in range(6):
            url = clean_url(url)
            left = max(0.1, min(10, deadline - time.monotonic()))
            try:
                with pool.stream("GET", url,
                                 headers={"User-Agent": AGENT, "Accept": "text/html,*/*",
                                          "Accept-Encoding": "identity"},
                                 extensions={"timeout": {k: left for k in ("connect", "read", "write", "pool")}},
                                 ) as r:
                    headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in r.headers}
                    if r.status in (301, 302, 303, 307, 308) and headers.get("location"):
                        url = urljoin(url, headers["location"])
                        continue
                    waited = time.monotonic() - start
                    return Fetched(url, r.status, headers, _read(r, headers, cap, deadline), waited)
            except (httpcore.ConnectError, ssl.SSLError) as exc:
                if "CERTIFICATE" in str(exc).upper():
                    raise BadCertificate("The site's security certificate is broken.") from exc
                raise FetchError("Couldn't connect to that site.") from exc
            except httpcore.TimeoutException as exc:
                raise FetchError("The site took too long to respond.") from exc
            except (httpcore.NetworkError, httpcore.ProtocolError, httpcore.UnsupportedProtocol, zlib.error) as exc:
                raise FetchError("The site sent a reply we couldn't read.") from exc
            finally:
                if time.monotonic() > deadline:
                    raise FetchError("The site took too long to respond.")
    raise FetchError("The site redirects too many times.")
