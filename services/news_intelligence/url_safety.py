"""SSRF guard for outbound news retrieval.

Every URL that the news-intelligence context is about to fetch passes through
:func:`ensure_safe_url` first. This module exists because the article URLs and
feed URLs we handle are *untrusted input*: a malicious or compromised feed could
point at ``http://169.254.169.254/latest/meta-data/iam/`` (cloud metadata), at a
loopback admin port, or at ``file:///etc/passwd``. Fetching any of those from the
application server would turn a news poller into an internal-network proxy.

Policy (defaults are the strict ones):

* ``https`` only, unless a host is explicitly listed in ``http_allowlist``.
* ``http``/``https`` schemes only -- ``file:``, ``ftp:``, ``gopher:``,
  ``data:``, ``javascript:`` ... are always refused.
* No userinfo (``https://user:pass@host/``) -- refuses URL-embedded credentials
  and the classic ``https://trusted.example@evil.example/`` confusion.
* The host must not be a loopback/private/link-local/reserved/unspecified
  address, and every address the host resolves to must be globally routable.
* Deny-by-name for ``localhost``, ``*.localhost``, ``*.local``, ``*.internal``,
  cloud metadata hostnames, plus numeric/hex-encoded IPv4 spellings
  (``2130706433`` / ``0x7f000001``) that bypass naive string checks.
* Redirects are *not* followed by the adapters (a redirect is a second,
  un-vetted SSRF hop). A 3xx therefore fails the fetch.

Host-allowlist mode
-------------------
Setting :attr:`UrlSafetyPolicy.host_allowlist` restricts fetching to a fixed set
of publisher hosts/suffixes. In that mode DNS resolution is intentionally
skipped: the allowlist *is* the authority -- an operator has already decided the
host is trustworthy, so resolution failures (offline builds, split-horizon
corporate DNS) must not break collection. That also makes the policy testable
without touching DNS, which is why the unit tests use it.

Nothing here dials the network. Resolution happens only through the injectable
``resolver`` (default: ``socket.getaddrinfo``).
"""

from __future__ import annotations

import ipaddress
import socket
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from urllib.parse import urlsplit, urlunsplit

from packages.common.errors import ValidationFailure

__all__ = [
    "DEFAULT_POLICY",
    "HostResolver",
    "SafeUrl",
    "UnsafeUrlError",
    "UrlSafetyPolicy",
    "ensure_safe_url",
    "is_url_safe",
    "registrable_domain",
]


class UnsafeUrlError(ValidationFailure):
    """A URL was refused by the outbound-fetch safety policy."""

    code = "UNSAFE_URL"
    http_status = 422


#: ``resolver(host) -> sequence of IP address strings``.
HostResolver = Callable[[str], Sequence[str]]

_ALLOWED_SCHEMES = frozenset({"http", "https"})

#: Hostnames that are refused regardless of what DNS says.
_DENIED_HOSTNAMES: frozenset[str] = frozenset(
    {
        "localhost",
        "localhost.localdomain",
        "ip6-localhost",
        "ip6-loopback",
        "metadata",
        "metadata.google.internal",
        "instance-data",
        "instance-data.ec2.internal",
        "kubernetes.default",
        "kubernetes.default.svc",
    }
)

#: Suffixes that are refused regardless of what DNS says.
_DENIED_HOST_SUFFIXES: tuple[str, ...] = (
    ".localhost",
    ".local",
    ".internal",
    ".home.arpa",
    ".in-addr.arpa",
    ".ip6.arpa",
)

_DEFAULT_PORTS = {"http": 80, "https": 443}

#: Common multi-label public suffixes so ``registrable_domain`` is not wrong for
#: ``bbc.co.uk`` or ``thehindu.co.in``. Deliberately a short, documented list --
#: this is a dedupe heuristic, not a Public Suffix List implementation.
_MULTI_LABEL_SUFFIXES: tuple[str, ...] = (
    "co.uk",
    "org.uk",
    "gov.uk",
    "ac.uk",
    "me.uk",
    "com.au",
    "net.au",
    "org.au",
    "co.in",
    "net.in",
    "org.in",
    "gov.in",
    "co.nz",
    "co.za",
    "co.jp",
    "com.br",
    "com.cn",
    "com.sg",
    "com.tr",
    "com.mx",
    "com.ar",
    "co.kr",
    "com.hk",
    "gov.sa",
    "com.sa",
    "gov.ae",
    "com.eg",
)


def _coerce_ip(host: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    """Return the address if ``host`` denotes one, including numeric spellings."""

    candidate = host.strip().strip("[]")
    if not candidate:
        return None
    try:
        return ipaddress.ip_address(candidate)
    except ValueError:
        pass
    # Integer-encoded IPv4 (``http://2130706433/``) and hex-encoded IPv4.
    text = candidate.lower()
    try:
        if text.startswith("0x"):
            value = int(text, 16)
        elif text.isdigit():
            value = int(text, 10)
        else:
            return None
    except ValueError:
        return None
    if 0 <= value <= 0xFFFFFFFF:
        # ``int`` -> packed IPv4 without going through struct for clarity.
        return ipaddress.IPv4Address(value)
    return None


def _is_disallowed_address(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """True when the address must never be fetched from this host."""

    if address.is_loopback or address.is_private or address.is_link_local:
        return True
    if address.is_multicast or address.is_reserved or address.is_unspecified:
        return True
    # IPv4-mapped IPv6 (``::ffff:127.0.0.1``) must inherit the IPv4 verdict.
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped is not None:
            return _is_disallowed_address(address.ipv4_mapped)
        if address.sixtofour is not None:
            return _is_disallowed_address(address.sixtofour)
        if address.teredo is not None:
            return addr_check_teredo(address.teredo)
    if not address.is_global:
        return True
    return False


def addr_check_teredo(pair: tuple[ipaddress.IPv4Address, ipaddress.IPv4Address]) -> bool:
    return any(_is_disallowed_address(part) for part in pair)


def _default_resolver(host: str) -> Sequence[str]:
    """Resolve ``host`` through the OS resolver (no network in tests)."""

    try:
        infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    except OSError as exc:  # pragma: no cover - depends on environment DNS
        raise UnsafeUrlError(
            f"cannot resolve news host {host!r}; refusing to fetch", details={"host": host}
        ) from exc
    addresses = sorted({str(info[4][0]) for info in infos})
    if not addresses:  # pragma: no cover - resolver always yields something
        raise UnsafeUrlError(f"host {host!r} resolved to no addresses", details={"host": host})
    return addresses


@dataclass(frozen=True, slots=True)
class UrlSafetyPolicy:
    """Outbound fetch safety policy.

    Attributes
    ----------
    host_allowlist:
        When set, only these hosts (exact) or suffixes (``eia.gov`` also allows
        ``www.eia.gov``; ``*.eia.gov`` allows subdomains only) may be fetched,
        and DNS resolution is skipped because the allowlist is authoritative.
        ``None`` means "any host, subject to address checks".
    allow_http:
        Permit plain ``http`` for hosts listed in :attr:`http_allowlist` only.
        Never enable globally: credentials and article content would travel in
        clear text.
    allow_private_network:
        Escape hatch for a self-hosted, air-gapped feed mirror. Off by default
        and never set by the production registry.
    resolver:
        Injectable DNS resolver; must return IP address strings.
    """

    host_allowlist: frozenset[str] | None = None
    allow_http: bool = False
    http_allowlist: frozenset[str] = frozenset()
    allow_private_network: bool = False
    resolver: HostResolver | None = field(default=None, repr=False, compare=False)

    def allows_host(self, host: str) -> bool:
        if self.host_allowlist is None:
            return True
        lowered = host.lower().strip().strip(".")
        for entry in self.host_allowlist:
            candidate = entry.lower().strip()
            if candidate.startswith("*."):
                if lowered.endswith(candidate[1:]):
                    return True
                continue
            if lowered == candidate or lowered.endswith(f".{candidate}"):
                return True
        return False

    def allows_http(self, host: str) -> bool:
        if not self.allow_http:
            return False
        lowered = host.lower().strip()
        return any(
            lowered == entry.lower().strip() or lowered.endswith(f".{entry.lower().strip()}")
            for entry in self.http_allowlist
        )


DEFAULT_POLICY = UrlSafetyPolicy()


@dataclass(frozen=True, slots=True)
class SafeUrl:
    """A URL that passed the safety policy, decomposed for the caller."""

    url: str
    scheme: str
    host: str
    port: int | None

    @property
    def is_https(self) -> bool:
        return self.scheme == "https"

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.url


def ensure_safe_url(url: str, policy: UrlSafetyPolicy | None = None) -> SafeUrl:
    """Validate ``url`` and return a :class:`SafeUrl`; raise ``UnsafeUrlError``.

    This function is the only sanctioned way to turn an untrusted string into a
    fetchable URL in this bounded context.
    """

    active = policy or DEFAULT_POLICY
    if not isinstance(url, str) or not url.strip():
        raise UnsafeUrlError("empty news URL refused")
    text = url.strip()

    # Refuse control characters and whitespace-embedded URLs outright: these are
    # header-injection / parser-confusion vectors.
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in text):
        raise UnsafeUrlError("URL contains control characters", details={"url": text[:120]})
    if " " in text or "\t" in text:
        raise UnsafeUrlError("URL contains whitespace", details={"url": text[:120]})

    try:
        parts = urlsplit(text)
    except ValueError as exc:
        raise UnsafeUrlError("unparseable news URL", details={"url": text[:120]}) from exc

    scheme = (parts.scheme or "").lower()
    if scheme not in _ALLOWED_SCHEMES:
        raise UnsafeUrlError(
            f"scheme {scheme or '<none>'!r} is not an allowed news transport "
            "(https required unless a host is explicitly http-allowlisted)",
            details={"url": text[:120], "scheme": scheme},
        )

    if "@" in parts.netloc:
        raise UnsafeUrlError(
            "URL-embedded credentials are refused", details={"url": text[:120]}
        )

    host = (parts.hostname or "").strip().lower()
    if not host:
        raise UnsafeUrlError("news URL has no host", details={"url": text[:120]})

    if host in _DENIED_HOSTNAMES or host.endswith(_DENIED_HOST_SUFFIXES):
        raise UnsafeUrlError(
            f"host {host!r} is a local/metadata hostname and is never fetched",
            details={"host": host},
        )

    if scheme == "http" and not active.allows_http(host):
        raise UnsafeUrlError(
            f"plain http is refused for host {host!r}; news transport must be https",
            details={"host": host},
        )

    if not active.allows_host(host):
        raise UnsafeUrlError(
            f"host {host!r} is not on the configured news host allowlist",
            details={"host": host},
        )

    try:
        port = parts.port
    except ValueError as exc:
        raise UnsafeUrlError("invalid port in news URL", details={"host": host}) from exc
    if port is not None and not (1 <= port <= 65535):
        raise UnsafeUrlError("port out of range in news URL", details={"host": host, "port": port})

    if not active.allow_private_network:
        literal = _coerce_ip(host)
        if literal is not None:
            if _is_disallowed_address(literal):
                raise UnsafeUrlError(
                    f"host {host!r} resolves to a private/loopback/link-local address",
                    details={"host": host, "address": str(literal)},
                )
        elif active.host_allowlist is None:
            resolver = active.resolver or _default_resolver
            for raw in resolver(host):
                try:
                    address = ipaddress.ip_address(str(raw))
                except ValueError as exc:  # pragma: no cover - resolver contract
                    raise UnsafeUrlError(
                        "resolver returned a non-address", details={"host": host}
                    ) from exc
                if _is_disallowed_address(address):
                    # DNS-rebinding style attack: a public name pointing inwards.
                    raise UnsafeUrlError(
                        f"host {host!r} resolves to disallowed address {address}",
                        details={"host": host, "address": str(address)},
                    )

    normalised = urlunsplit(
        (
            scheme,
            _netloc(host, port, scheme),
            parts.path or "/",
            parts.query,
            parts.fragment,
        )
    )
    return SafeUrl(url=normalised, scheme=scheme, host=host, port=port)


def _netloc(host: str, port: int | None, scheme: str) -> str:
    rendered = f"[{host}]" if ":" in host and not host.startswith("[") else host
    if port is not None and port != _DEFAULT_PORTS.get(scheme):
        return f"{rendered}:{port}"
    return rendered


def is_url_safe(url: str, policy: UrlSafetyPolicy | None = None) -> bool:
    """Non-raising convenience wrapper used by tests and health probes."""

    try:
        ensure_safe_url(url, policy)
    except UnsafeUrlError:
        return False
    return True


def registrable_domain(host_or_url: str) -> str:
    """Best-effort registrable domain ("publisher identity") for dedupe counting.

    ``https://oil.example.co.uk/a`` -> ``example.co.uk``. A short documented
    suffix list handles the common multi-label public suffixes; unknown
    multi-label TLDs fall back to the last two labels, which is the conservative
    choice for *counting independent sources* (it can only merge, never split).
    """

    if not host_or_url:
        return ""
    host = host_or_url
    if "://" in host or "/" in host:
        try:
            host = urlsplit(host).hostname or ""
        except ValueError:
            return ""
    host = host.strip().lower().strip(".")
    if not host:
        return ""
    literal = _coerce_ip(host)
    if literal is not None:
        return str(literal)
    labels = [label for label in host.split(".") if label]
    if len(labels) <= 2:
        return ".".join(labels)
    tail_two = ".".join(labels[-2:])
    if tail_two in _MULTI_LABEL_SUFFIXES and len(labels) >= 3:
        return ".".join(labels[-3:])
    return tail_two


def unique_hosts(urls: Iterable[str]) -> set[str]:
    """Return the set of registrable domains for ``urls`` (ignoring blanks)."""

    result: set[str] = set()
    for url in urls:
        domain = registrable_domain(url)
        if domain:
            result.add(domain)
    return result
