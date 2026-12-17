"""Free-first, deterministic news intelligence for HES Trade Agent.

Ranks supplied news items and emits an evidence-bearing brief for the Mother
Orchestrator. It does not predict prices or place orders. Network collection
is an optional adapter; analysis remains pure and testable.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from hashlib import sha256
import http.client
import ipaddress
import queue
import secrets
import socket
import threading
import ssl
import struct
import time
from typing import Iterable, Mapping, Sequence

from .news_education_v1 import build_news_item_interpretation_v1
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen, HTTPRedirectHandler, build_opener
from urllib.parse import urlsplit, urljoin
from pathlib import Path
import json
import re
import xml.etree.ElementTree as ET

_SYSTEM_DNS_RESOLUTION_SLOT = threading.BoundedSemaphore(1)


@dataclass(frozen=True)
class NewsItem:
    title: str
    summary: str = ""
    source: str = "unknown"
    url: str = ""
    published_at: str = ""
    language: str = "en"
    market_tags: tuple[str, ...] = ()
    source_id: str = ""
    feed_payload_sha256: str = ""
    retrieved_at: str = ""
    raw_item_sha256: str = ""
    publisher: str = ""
    content_label: str = ""


@dataclass(frozen=True)
class MarketContext:
    market: str
    symbol: str = ""
    regime: str = "unknown"
    timeframe: str = ""
    observed_at: str = ""
    venue: str = ""


@dataclass(frozen=True)
class NewsFinding:
    item_id: str
    title: str
    source: str
    url: str
    published_at: str
    age_minutes: float | None
    relevance: float
    impact: float
    directional_bias: str
    confidence: float
    categories: tuple[str, ...]
    matched_terms: tuple[str, ...]
    reasons: tuple[str, ...]
    freshness: str
    caveats: tuple[str, ...]
    interpretation: Mapping[str, object] | None = None


@dataclass(frozen=True)
class NewsBrief:
    schema_version: str
    generated_at: str
    context: Mapping[str, str]
    status: str
    headline: str
    findings: tuple[NewsFinding, ...]
    market_implications: tuple[str, ...]
    mother_agent_summary: str
    suggested_action: str
    veto_flags: tuple[str, ...]
    provenance: Mapping[str, object]

    def to_dict(self) -> dict:
        return asdict(self)

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, sort_keys=True)

    def to_mother_payload(self) -> dict:
        """Return the compact, explicit handoff consumed by Mother Agent."""
        return {
            "schema_version": self.schema_version,
            "status": self.status,
            "context": dict(self.context),
            "summary": self.mother_agent_summary,
            "market_implications": list(self.market_implications),
            "suggested_action": self.suggested_action,
            "veto_flags": list(self.veto_flags),
            "top_findings": [asdict(item) for item in self.findings[:3]],
            "provenance": dict(self.provenance),
            "news_alone_can_authorize_trade": False,
        }


# Small, inspectable lexicons. Scores are heuristics, not calibrated probabilities.
_CATEGORY_TERMS = {
    "monetary_policy": ("fed", "federal reserve", "interest rate", "rate cut", "rate hike",
                        "central bank", "ecb", "fomc", "powell", "inflation", "cpi", "pce"),
    "regulation": ("regulation", "regulator", "sec", "lawsuit", "ban", "approved", "approval",
                   "etf", "legislation", "sanction", "تحریم", "قانون", "مجوز"),
    "security": ("hack", "exploit", "breach", "theft", "attack", "stolen", "outage", "vulnerability",
                 "هک", "حمله", "سرقت"),
    "exchange": ("exchange", "trading halted", "withdrawals suspended", "listing", "delisting", "delist",
                 "صرافی", "توقف معاملات"),
    "macro": ("recession", "gdp", "jobs report", "nonfarm payroll", "unemployment",
              "treasury yield", "bond yield", "geopolitical", "war", "oil price", "نفت"),
    "crypto_market": ("bitcoin", "btc", "ethereum", "eth", "crypto", "cryptocurrency",
                      "stablecoin", "liquidation", "fund flows", "on-chain", "بیت کوین"),
    "equities": ("earnings", "revenue", "guidance", "stock buyback", "dividend", "shares",
                 "stock market", "stocks", "بورس", "شاخص کل", "سازمان بورس", "کدال", "tsetmc",
                 "سهام", "بازار سهام", "درآمد شرکت", "سود شرکت"),
    "fx": ("forex", "currency", "exchange rate", "dollar index", "dxy", "eur/usd", "usd/jpy"),
    "commodities": ("gold", "silver", "oil", "crude", "copper", "platinum", "palladium",
                    "commodity", "commodities", "طلا", "نفت", "نقره", "مس"),
}
_POSITIVE = ("approved", "approval", "inflow", "record high", "adoption", "partnership",
             "rate cut", "beats expectations", "bullish", "recovery", "افزایش پذیرش")
_NEGATIVE = ("hack", "exploit", "breach", "ban", "lawsuit", "outflow", "liquidation",
             "misses expectations", "default", "bankruptcy", "war", "sanction",
             "withdrawals suspended", "bearish", "هک", "ممنوعیت", "ورشکستگی")
_HIGH_IMPACT = ("emergency", "unexpected", "surprise", "halted", "suspended", "delisting", "delist", "hack",
                "exploit", "breach", "theft", "attack", "rate decision", "cpi", "fomc", "war", "default",
                "bankruptcy", "liquidation", "فوری")
HIGH_IMPACT_CONFIRMATION_WINDOW_MINUTES = 180
_MARKET_ALIASES = {
    # Broad market terms only; asset tickers/names are matched separately.
    "crypto": ("crypto", "cryptocurrency", "stablecoin", "blockchain",
               "binance", "coinbase", "kraken", "bybit", "okx", "بیت کوین", "رمزارز"),
    "fx": ("forex", "currency", "dollar", "euro", "yen", "gbp", "eur/usd", "usd/jpy", "dxy"),
    "forex": ("forex", "currency", "dollar", "euro", "yen", "gbp", "eur/usd", "usd/jpy", "dxy"),
    "equities": ("stock", "stocks", "stock market", "shares", "equity", "earnings", "nasdaq", "s&p 500", "dow jones"),
    "us_equities": ("stock", "stocks", "stock market", "shares", "equity", "earnings", "nasdaq", "s&p 500", "dow jones"),
    "iran_equities": ("بورس", "شاخص کل", "سازمان بورس", "کدال", "tsetmc", "سهام", "بازار سهام"),
    "iran_stocks": ("بورس", "شاخص کل", "سازمان بورس", "کدال", "tsetmc", "سهام", "بازار سهام"),
    "commodities": ("gold", "silver", "oil", "crude", "copper", "platinum", "palladium", "طلا", "نفت", "نقره", "مس"),
    "metals": ("gold", "silver", "copper", "platinum", "palladium", "طلا", "نقره", "مس"),
}


def _text(item: NewsItem) -> str:
    return f"{item.title} {item.summary}".casefold()


def _contains(text: str, phrase: str) -> bool:
    if len(phrase) <= 4 and phrase.isascii() and phrase.replace("/", "").isalpha():
        return re.search(r"(?<![a-z0-9])" + re.escape(phrase) + r"(?![a-z0-9])", text) is not None
    return phrase.casefold() in text


def _event_cluster_key(title: str, item_id: str, published_at: str | None = None) -> str:
    """Conservative deterministic grouping; time-bucket recurring event families."""
    value = title.casefold()
    month = published_at[:7] if isinstance(published_at, str) and len(published_at) >= 7 else "unknown"
    if "eu entity" in value and any(term in value for term in ("theft", "hack", "breach")):
        return f"eu_entity_crypto_theft:{month}"
    if "mercado bitcoin" in value and any(term in value for term in ("theft", "hack", "breach")):
        return f"mercado_bitcoin_security_incident:{month}"
    if "binance" in value and any(term in value for term in ("hack", "theft", "breach", "attack")):
        return f"binance_security_incident:{month}"
    if "fomc" in value:
        return f"fomc_policy_event:{month}"
    if "cpi" in value or "consumer price index" in value:
        return f"us_cpi_release:{month}"
    return "item:" + item_id


def _parse_time(value: str) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        try:
            parsed = parsedate_to_datetime(value)
        except (TypeError, ValueError, OverflowError):
            return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(timezone.utc)


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def load_source_registry(path: str | Path) -> dict:
    """Load and validate the operator-maintained news-source registry.

    An enabled source must have passed a separate qualification review. This
    loader does not promote candidates or make network requests.
    """
    try:
        registry = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("news source registry unreadable or invalid JSON") from exc
    if registry.get("schema_version") != "hes.news_sources.v1":
        raise ValueError("unsupported news source registry schema")
    sources = registry.get("sources")
    if not isinstance(sources, list):
        raise ValueError("registry sources must be a list")
    seen = set()
    for source in sources:
        if not isinstance(source, dict):
            raise ValueError("each source must be an object")
        source_id = source.get("id")
        url = source.get("url", "")
        if not isinstance(source_id, str) or not source_id or source_id in seen:
            raise ValueError("source ids must be unique non-empty strings")
        seen.add(source_id)
        parsed = urlsplit(url)
        if parsed.scheme != "https" or not parsed.hostname:
            raise ValueError(f"source {source_id} must use HTTPS")
        if source.get("host") != parsed.hostname:
            raise ValueError(f"source {source_id} host does not match URL")
        if not isinstance(source.get("enabled"), bool):
            raise ValueError(f"source {source_id} enabled must be boolean")
        if source["enabled"] and source.get("qualification_status") != "qualified":
            raise ValueError(f"source {source_id} cannot be enabled before qualification")
        timeout_seconds = source.get("timeout_seconds", 5.0)
        if (isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, (int, float))
                or not 0.1 <= timeout_seconds <= 15):
            raise ValueError(f"source {source_id} timeout_seconds must be between 0.1 and 15")
        source_type = source.get("type", "rss")
        if source_type not in {"rss", "gate_announcements"}:
            raise ValueError(f"source {source_id} has unsupported source type")
        if source_type == "gate_announcements" and (parsed.hostname != "api.gateio.ws" or parsed.path != "/api/v4/ann/list_article"):
            raise ValueError(f"source {source_id} has an unapproved Gate announcement endpoint")
        dns_resolvers = source.get("dns_fallback_resolvers", [])
        if (not isinstance(dns_resolvers, list) or len(dns_resolvers) > 2
                or any(not isinstance(value, str) for value in dns_resolvers)):
            raise ValueError(f"source {source_id} dns_fallback_resolvers must contain at most two IPv4 addresses")
        for resolver in dns_resolvers:
            try:
                resolver_ip = ipaddress.ip_address(resolver)
            except ValueError as exc:
                raise ValueError(f"source {source_id} has an invalid DNS fallback resolver") from exc
            if resolver_ip.version != 4 or not resolver_ip.is_global:
                raise ValueError(f"source {source_id} DNS fallback resolvers must be public IPv4 addresses")
        if not isinstance(source.get("markets"), list) or not source["markets"]:
            raise ValueError(f"source {source_id} must declare market coverage")
        if source.get("source_scope") not in {"international", "domestic", "venue"}:
            raise ValueError(f"source {source_id} must declare a valid source_scope")
    source_map = {source["id"]: source for source in sources}
    profiles = registry.get("market_profiles", {})
    if not isinstance(profiles, dict):
        raise ValueError("market_profiles must be an object")
    for market, profile in profiles.items():
        if not isinstance(profile, dict):
            raise ValueError(f"market profile {market} must be an object")
        source_ids = profile.get("source_ids", [])
        if not isinstance(source_ids, list) or any(source_id not in source_map for source_id in source_ids):
            raise ValueError(f"market profile {market} has invalid source_ids")
        scoped_ids = []
        for scope in ("international", "domestic", "venue"):
            ids = profile.get(f"{scope}_source_ids")
            if not isinstance(ids, list):
                raise ValueError(f"market profile {market} must declare {scope}_source_ids")
            for source_id in ids:
                if source_id not in source_ids or source_map[source_id]["source_scope"] != scope:
                    raise ValueError(f"market profile {market} has invalid {scope} source mapping")
            scoped_ids.extend(ids)
        if set(scoped_ids) != set(source_ids) or len(scoped_ids) != len(set(scoped_ids)):
            raise ValueError(f"market profile {market} source scopes must partition source_ids")
    return registry


class _RejectRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _read_dns_name(packet: bytes, offset: int) -> tuple[str, int]:
    """Decode one DNS name, including compression pointers."""
    labels = []
    resume_offset = None
    visited = set()
    while True:
        if offset >= len(packet):
            raise ValueError("truncated DNS name")
        length = packet[offset]
        if length & 0xC0 == 0xC0:
            if offset + 1 >= len(packet):
                raise ValueError("truncated DNS compression pointer")
            pointer = ((length & 0x3F) << 8) | packet[offset + 1]
            if pointer in visited or pointer >= len(packet):
                raise ValueError("invalid DNS compression pointer")
            visited.add(pointer)
            if resume_offset is None:
                resume_offset = offset + 2
            offset = pointer
            continue
        if length & 0xC0:
            raise ValueError("unsupported DNS label encoding")
        offset += 1
        if length == 0:
            return ".".join(labels), resume_offset if resume_offset is not None else offset
        end = offset + length
        if end > len(packet):
            raise ValueError("truncated DNS label")
        labels.append(packet[offset:end].decode("ascii"))
        offset = end


def _parse_dns_a_response(packet: bytes, transaction_id: int, expected_host: str) -> list[str]:
    """Return public IPv4 A answers from one bounded DNS response."""
    if len(packet) < 12:
        raise ValueError("truncated DNS response")
    response_id, flags, question_count, answer_count, _, _ = struct.unpack_from("!HHHHHH", packet, 0)
    if (response_id != transaction_id or not flags & 0x8000 or flags & 0x000F
            or flags & 0x0200 or question_count != 1):
        raise ValueError("invalid DNS response")
    question_name, offset = _read_dns_name(packet, 12)
    if offset + 4 > len(packet):
        raise ValueError("truncated DNS question")
    question_type, question_class = struct.unpack_from("!HH", packet, offset)
    if question_name.casefold() != expected_host.casefold() or (question_type, question_class) != (1, 1):
        raise ValueError("DNS response question mismatch")
    offset += 4
    addresses = []
    for _ in range(answer_count):
        _, offset = _read_dns_name(packet, offset)
        if offset + 10 > len(packet):
            raise ValueError("truncated DNS answer")
        record_type, record_class, _, data_length = struct.unpack_from("!HHIH", packet, offset)
        offset += 10
        data_end = offset + data_length
        if data_end > len(packet):
            raise ValueError("truncated DNS record data")
        if record_type == 1 and record_class == 1 and data_length == 4:
            address = socket.inet_ntoa(packet[offset:data_end])
            if ipaddress.ip_address(address).is_global and address not in addresses:
                addresses.append(address)
        offset = data_end
    return addresses


def _query_dns_a(host: str, resolver: str, *, timeout_seconds: float = 1.0) -> list[str]:
    """Query one explicitly configured public IPv4 DNS resolver over UDP."""
    resolver_ip = ipaddress.ip_address(resolver)
    if resolver_ip.version != 4 or not resolver_ip.is_global:
        raise ValueError("DNS fallback resolver must be a public IPv4 address")
    labels = host.encode("idna").split(b".")
    if not labels or any(not label or len(label) > 63 for label in labels):
        raise ValueError("invalid DNS query hostname")
    question_name = b"".join(bytes((len(label),)) + label for label in labels) + b"\x00"
    transaction_id = secrets.randbelow(65536)
    query = (struct.pack("!HHHHHH", transaction_id, 0x0100, 1, 0, 0, 0)
             + question_name + struct.pack("!HH", 1, 1))
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.settimeout(timeout_seconds)
        sock.connect((resolver, 53))
        sock.send(query)
        packet = sock.recv(4096)
    return _parse_dns_a_response(packet, transaction_id, host)


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    """HTTPS connection to a resolved IP while preserving hostname SNI."""
    def __init__(self, host: str, address: str, **kwargs):
        self._pinned_address = address
        super().__init__(host, **kwargs)

    def connect(self):
        raw = socket.create_connection((self._pinned_address, self.port), self.timeout, self.source_address)
        self.sock = self._context.wrap_socket(raw, server_hostname=self.host)


def _system_ipv4_addresses(host: str, *, timeout_seconds: float = 1.0) -> list[str]:
    """Resolve with the system resolver without allowing libc DNS to stall the caller.

    getaddrinfo has no portable per-call timeout. Run it on a daemon thread and
    bound how long this request waits; a late resolver result is safely ignored.
    """
    if timeout_seconds <= 0:
        return []
    if not _SYSTEM_DNS_RESOLUTION_SLOT.acquire(blocking=False):
        return []
    result_queue: queue.Queue = queue.Queue(maxsize=1)

    def resolve() -> None:
        try:
            result_queue.put_nowait(socket.getaddrinfo(
                host, 443, socket.AF_INET, socket.SOCK_STREAM,
            ))
        except Exception:
            try:
                result_queue.put_nowait([])
            except queue.Full:
                pass
        finally:
            _SYSTEM_DNS_RESOLUTION_SLOT.release()

    resolver_thread = threading.Thread(target=resolve, name="hes-news-system-dns", daemon=True)
    try:
        resolver_thread.start()
    except RuntimeError:
        _SYSTEM_DNS_RESOLUTION_SLOT.release()
        return []
    try:
        results = result_queue.get(timeout=timeout_seconds)
    except queue.Empty:
        return []
    addresses = []
    for result in results:
        try:
            address = result[4][0]
            if ipaddress.ip_address(address).is_global and address not in addresses:
                addresses.append(address)
        except (IndexError, ValueError, TypeError):
            continue
    return addresses


def _fetch_rss_payload_from_ip(url: str, address: str, *, timeout_seconds: float,
                               max_bytes: int) -> bytes:
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError("only HTTPS feed URLs are accepted")
    connection = _PinnedHTTPSConnection(
        parsed.hostname, address, port=parsed.port or 443,
        timeout=timeout_seconds, context=ssl.create_default_context(),
    )
    path = parsed.path or "/"
    if parsed.query:
        path += "?" + parsed.query
    try:
        connection.request("GET", path, headers={
            "User-Agent": "HES-Trade-Agent-News/1.0",
            "Accept": "application/rss+xml, application/atom+xml, application/xml",
        })
        response = connection.getresponse()
        if 300 <= response.status < 400:
            raise HTTPError(url, response.status, "redirect rejected", response.headers, None)
        if not 200 <= response.status < 300:
            raise HTTPError(url, response.status, response.reason, response.headers, None)
        return response.read(max_bytes + 1)
    finally:
        connection.close()


def _fetch_rss_payload_with_dns_fallback(url: str, *, timeout_seconds: float,
                                         max_bytes: int,
                                         dns_fallback_resolvers: Sequence[str]) -> bytes:
    host = urlsplit(url).hostname
    if not host:
        raise ValueError("only HTTPS feed URLs are accepted")
    deadline = time.monotonic() + timeout_seconds
    system_addresses = _system_ipv4_addresses(
        host, timeout_seconds=min(1.0, max(0.0, deadline - time.monotonic())),
    )
    fallback_addresses = []
    failures = []
    max_attempts = max(1, len(system_addresses) + 2 * len(dns_fallback_resolvers))
    attempt_timeout = min(4.0, max(0.5, timeout_seconds / max_attempts))

    def try_addresses(addresses: Sequence[str]) -> bytes | None:
        for address in addresses:
            remaining = deadline - time.monotonic()
            if remaining <= 0.1:
                break
            try:
                payload = _fetch_rss_payload_from_ip(
                    url, address, timeout_seconds=min(attempt_timeout, remaining), max_bytes=max_bytes,
                )
                if len(payload) > max_bytes:
                    raise ValueError("feed exceeds configured size limit")
                return payload
            except HTTPError as exc:
                # Redirects and client errors are policy/source failures, not CDN failover signals.
                if 300 <= exc.code < 500:
                    raise ValueError(f"news source unavailable: {type(exc).__name__}") from exc
                failures.append(type(exc).__name__)
            except (URLError, TimeoutError, OSError, http.client.HTTPException) as exc:
                failures.append(type(exc).__name__)
        return None

    # Prefer the host's normal resolver. Only query public fallback resolvers
    # after every system-resolved CDN address has failed.
    payload = try_addresses(system_addresses)
    if payload is not None:
        return payload
    for resolver in dns_fallback_resolvers:
        remaining = deadline - time.monotonic()
        if remaining <= 0.1:
            break
        try:
            answers = _query_dns_a(
                host, resolver, timeout_seconds=min(1.0, remaining / max(1, len(dns_fallback_resolvers))),
            )
            for address in answers:
                if address not in system_addresses and address not in fallback_addresses:
                    fallback_addresses.append(address)
        except (OSError, ValueError) as exc:
            failures.append(type(exc).__name__)
    payload = try_addresses(fallback_addresses)
    if payload is not None:
        return payload
    detail = failures[-1] if failures else "TimeoutError"
    raise ValueError(f"news source unavailable: {detail}")


def fetch_rss(url: str, *, source: str, source_id: str = "", timeout_seconds: float = 5.0,
              max_bytes: int = 1_000_000,
              dns_fallback_resolvers: Sequence[str] = ()) -> list[NewsItem]:
    """Fetch one qualified RSS/Atom feed with bounded I/O and optional DNS failover.

    URLs and optional public DNS fallback resolvers must come from the validated
    operator registry. Redirects are rejected so the source host boundary holds.
    """
    if not url.startswith("https://"):
        raise ValueError("only HTTPS feed URLs are accepted")
    if not 0.1 <= timeout_seconds <= 15:
        raise ValueError("timeout_seconds must be between 0.1 and 15")
    if not 1024 <= max_bytes <= 2_000_000:
        raise ValueError("max_bytes must be between 1024 and 2000000")
    if dns_fallback_resolvers:
        payload = _fetch_rss_payload_with_dns_fallback(
            url, timeout_seconds=timeout_seconds, max_bytes=max_bytes,
            dns_fallback_resolvers=dns_fallback_resolvers,
        )
    else:
        request = Request(url, headers={"User-Agent": "HES-Trade-Agent-News/1.0",
                                        "Accept": "application/rss+xml, application/atom+xml, application/xml"})
        try:
            # Do not follow redirects: the final host must never silently escape
            # the operator-qualified registry host boundary.
            with build_opener(_RejectRedirects()).open(request, timeout=timeout_seconds) as response:
                payload = response.read(max_bytes + 1)
        except (URLError, TimeoutError, OSError) as exc:
            raise ValueError(f"news source unavailable: {type(exc).__name__}") from exc
        if len(payload) > max_bytes:
            raise ValueError("feed exceeds configured size limit")

    payload_digest = sha256(payload).hexdigest()
    retrieved_at = _iso(datetime.now(timezone.utc))
    try:
        root = ET.fromstring(payload)
    except ET.ParseError as exc:
        raise ValueError("invalid RSS/Atom XML") from exc

    items = []
    for node in root.iter():
        if node.tag.rsplit("}", 1)[-1].casefold() not in {"item", "entry"}:
            continue
        fields = {}
        link = ""
        publisher = ""
        content_labels = []
        for element in node.iter():
            name = element.tag.rsplit("}", 1)[-1].casefold()
            if name in {"title", "description", "summary", "content", "pubdate", "published", "updated", "date"} and element.text:
                fields.setdefault(name, element.text.strip())
            elif name == "source" and element.text:
                publisher = element.text.strip()
            elif name == "category" and element.text:
                content_labels.append(element.text.strip())
        for element in node:
            if element.tag.rsplit("}", 1)[-1].casefold() == "link":
                link = element.attrib.get("href", "") or (element.text or "").strip()
                if link:
                    break
        title = fields.get("title", "")
        if title:
            # Feed-provided links are evidence references only; retain HTTPS URLs.
            if link:
                parsed_link = urlsplit(link)
                if parsed_link.scheme != "https" or not parsed_link.hostname:
                    link = ""
            items.append(NewsItem(title=title,
                summary=fields.get("description", fields.get("summary", fields.get("content", ""))),
                source=source, url=link,
                published_at=fields.get("pubdate", fields.get("published", fields.get("updated", fields.get("date", "")))),
                source_id=source_id or source, feed_payload_sha256=payload_digest,
                retrieved_at=retrieved_at,
                raw_item_sha256=sha256(ET.tostring(node, encoding="utf-8")).hexdigest(),
                publisher=publisher,
                content_label="; ".join(dict.fromkeys(content_labels))))
    return items



def fetch_gate_announcements(url: str, *, source: str, source_id: str,
                             language: str = "en", days: int = 3, page_size: int = 50,
                             timeout_seconds: float = 5.0, max_bytes: int = 1_000_000) -> list[NewsItem]:
    """Fetch Gate.io's documented public announcement list (no API key required)."""
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.hostname != "api.gateio.ws" or parsed.path != "/api/v4/ann/list_article":
        raise ValueError("unapproved Gate announcement endpoint")
    if language not in {"en", "cn"} or type(days) is not int or not 1 <= days <= 7:
        raise ValueError("invalid Gate announcement language or time window")
    if type(page_size) is not int or not 1 <= page_size <= 50:
        raise ValueError("invalid Gate announcement page size")
    if not 0.1 <= timeout_seconds <= 15 or not 1024 <= max_bytes <= 2_000_000:
        raise ValueError("invalid Gate announcement I/O limits")
    body = {"page": "1", "size": str(page_size), "lang": language,
            "timer": str(days), "filter_empty_content": 1}
    request = Request(url, data=json.dumps(body, separators=(",", ":")).encode("utf-8"),
                      headers={"User-Agent": "HES-Trade-Agent-News/1.0",
                               "Accept": "application/json",
                               "Content-Type": "application/json"}, method="POST")
    try:
        with build_opener(_RejectRedirects()).open(request, timeout=timeout_seconds) as response:
            payload = response.read(max_bytes + 1)
    except (URLError, TimeoutError, OSError) as exc:
        raise ValueError(f"news source unavailable: {type(exc).__name__}") from exc
    if len(payload) > max_bytes:
        raise ValueError("Gate announcement response exceeds configured size limit")
    digest = sha256(payload).hexdigest()
    retrieved_at = _iso(datetime.now(timezone.utc))
    try:
        document = json.loads(payload)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ValueError("invalid Gate announcement JSON") from exc
    if not isinstance(document, dict) or not isinstance(document.get("data"), dict):
        raise ValueError("Gate announcement response schema is invalid")
    if document.get("code") != 0:
        raise ValueError("Gate announcement API returned a non-zero business code")
    rows = document["data"].get("list")
    if not isinstance(rows, list):
        raise ValueError("Gate announcement response list is invalid")
    items = []
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("title"), str) or not row["title"].strip():
            continue
        published_at = ""
        raw_timestamp = row.get("release_timestamp")
        try:
            timestamp = int(raw_timestamp)
            if timestamp > 0 and timestamp <= int(datetime.now(timezone.utc).timestamp()) + 30 * 24 * 3600:
                published_at = _iso(datetime.fromtimestamp(timestamp, timezone.utc))
        except (TypeError, ValueError, OverflowError, OSError):
            pass
        article_path = row.get("url", "")
        article_url = ""
        if isinstance(article_path, str) and article_path.startswith("/announcements/article/") and ".." not in article_path:
            candidate = urljoin("https://www.gate.io", article_path)
            parsed_article = urlsplit(candidate)
            if parsed_article.scheme == "https" and parsed_article.hostname == "www.gate.io":
                article_url = candidate
        item_digest = sha256(json.dumps(row, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")).hexdigest()
        items.append(NewsItem(
            title=row["title"].strip(), summary=str(row.get("brief") or ""),
            source=source, url=article_url, published_at=published_at,
            language=language, source_id=source_id, feed_payload_sha256=digest,
            retrieved_at=retrieved_at, raw_item_sha256=item_digest,
        ))
    return items


class NewsIntelligenceBrain:
    """Market-aware news ranking and compact Mother Agent handoff."""

    def __init__(self, *, max_age_hours: float = 72, max_findings: int = 8,
                 high_impact_threshold: float = 0.65, min_relevance: float = 0.35):
        if max_age_hours <= 0 or max_findings < 1 or not 0 <= high_impact_threshold <= 1 or not 0 <= min_relevance <= 1:
            raise ValueError("invalid news-brain configuration")
        self.max_age_hours = max_age_hours
        self.max_findings = max_findings
        self.high_impact_threshold = high_impact_threshold
        self.min_relevance = min_relevance

    def run_from_registry(self, registry_path: str | Path, context: MarketContext,
                          *, now: datetime | None = None) -> NewsBrief:
        """Collect from enabled market sources, then build the Mother Agent brief.

        No enabled source is treated as incomplete coverage, not as evidence
        that no news exists. Per-source health and failures are retained.
        """
        registry = load_source_registry(registry_path)
        registry_sha256 = sha256(Path(registry_path).read_bytes()).hexdigest()
        profile = registry.get("market_profiles", {}).get(context.market, {})
        allowed_ids = set(profile.get("source_ids", []))
        sources = [source for source in registry["sources"]
                   if source["enabled"] and source["id"] in allowed_ids
                   and context.market in source["markets"]]
        if not sources:
            brief = self.analyze([], context, now=now,
                                 source_failures=[f"no_enabled_sources_for_market:{context.market}"])
            brief = self._attach_profile_status(brief, profile)
            return replace(brief, provenance={
                **brief.provenance, "registry_sha256": registry_sha256, "source_health": []
            })
        items = []
        failures = []
        source_health = []
        for source in sources:
            try:
                if source.get("type", "rss") == "gate_announcements":
                    request_options = source.get("request", {})
                    source_items = fetch_gate_announcements(
                        source["url"], source=source["name"], source_id=source["id"],
                        language=request_options.get("language", "en"),
                        days=request_options.get("days", 3),
                        page_size=request_options.get("page_size", 50),
                        timeout_seconds=source.get("timeout_seconds", 5.0),
                    )
                else:
                    source_items = fetch_rss(
                        source["url"], source=source["name"], source_id=source["id"],
                        timeout_seconds=source.get("timeout_seconds", 5.0),
                        dns_fallback_resolvers=source.get("dns_fallback_resolvers", ()),
                    )
                items.extend(source_items)
                published_times = [
                    parsed for item in source_items
                    if (parsed := _parse_time(item.published_at)) is not None
                ]
                checked_at = datetime.now(timezone.utc)
                source_health.append({
                    "source_id": source["id"],
                    "source_scope": source["source_scope"],
                    "status": "ok" if source_items else "ok_empty",
                    "checked_at": _iso(checked_at),
                    "item_count": len(source_items),
                    "newest_published_at": _iso(max(published_times)) if published_times else None,
                    "feed_payload_sha256": (
                        source_items[0].feed_payload_sha256 if source_items else None
                    ),
                })
            except ValueError as exc:
                error_code = str(exc).split(":", 1)[0]
                failures.append(f"{source['id']}:{error_code}")
                checked_at = datetime.now(timezone.utc)
                source_health.append({
                    "source_id": source["id"],
                    "source_scope": source["source_scope"],
                    "status": "failed",
                    "checked_at": _iso(checked_at),
                    "item_count": 0,
                    "newest_published_at": None,
                    "feed_payload_sha256": None,
                    "error_code": error_code,
                })
        brief = self.analyze(items, context, now=now, source_failures=failures)
        brief = self._attach_profile_status(brief, profile)
        return replace(brief, provenance={
            **brief.provenance, "registry_sha256": registry_sha256,
            "source_health": source_health,
        })

    @staticmethod
    def _attach_profile_status(brief: NewsBrief, profile: Mapping[str, object]) -> NewsBrief:
        """Expose partial market-source coverage without claiming completeness."""
        status = str(profile.get("status", "unknown"))
        note = str(profile.get("note", ""))
        provenance = dict(brief.provenance)
        provenance["source_profile_status"] = status
        if note:
            provenance["source_profile_note"] = note
        implications = list(brief.market_implications)
        if status not in {"qualified_complete", "complete"}:
            implications.append("News-source coverage profile is not complete: " + (note or status))
        summary = brief.mother_agent_summary + f"; source_profile_status={status}"
        return replace(brief, provenance=provenance,
                       market_implications=tuple(implications),
                       mother_agent_summary=summary)

    def analyze(self, items: Iterable[NewsItem], context: MarketContext,
                *, now: datetime | None = None, source_failures: Sequence[str] = ()) -> NewsBrief:
        now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        candidates: dict[str, tuple[NewsItem, datetime | None]] = {}
        stale_count = 0
        irrelevant_count = 0
        invalid_time_count = 0
        source_evidence: dict[tuple[str, str, str, str], dict[str, str]] = {}
        for item in items:
            if item.feed_payload_sha256:
                key = (item.source_id or item.source, item.feed_payload_sha256,
                       item.raw_item_sha256, item.retrieved_at)
                source_evidence[key] = {"source_id": key[0], "feed_payload_sha256": key[1],
                                        "raw_item_sha256": key[2], "retrieved_at": key[3],
                                        "publisher": item.publisher, "content_label": item.content_label, "url": item.url}
            if not item.title.strip():
                continue
            published = _parse_time(item.published_at)
            if item.published_at and published is None:
                invalid_time_count += 1
            age = (now - published).total_seconds() / 60 if published else None
            if age is not None and age > self.max_age_hours * 60:
                stale_count += 1
                continue
            key = sha256((item.url.strip() or (item.source + "|" + item.title.strip().casefold())).encode("utf-8")).hexdigest()[:16]
            previous = candidates.get(key)
            if previous is None or len(item.summary) > len(previous[0].summary):
                candidates[key] = (item, published)

        findings = []
        for key, (item, published) in candidates.items():
            text = _text(item)
            title_text = item.title.casefold()
            categories = tuple(
                category for category, terms in _CATEGORY_TERMS.items()
                if any(_contains(title_text if category == "security" else text, term) for term in terms)
            )
            matched = tuple(sorted({term for terms in _CATEGORY_TERMS.values() for term in terms
                                    if _contains(text, term)} | {term for term in _HIGH_IMPACT if _contains(text, term)}))
            explicit_tags = {tag.casefold() for tag in item.market_tags}
            market = context.market.casefold()
            aliases = _MARKET_ALIASES.get(market, (context.symbol.casefold(),) if context.symbol else ())
            market_match = any(term and _contains(text, term) for term in aliases)
            symbol_aliases = {
                "BTCUSDT": ("bitcoin", "btc", "بیت کوین"),
                "BTC_USDT": ("bitcoin", "btc", "بیت کوین"),
                "ETHUSDT": ("ethereum", "ether", "eth"),
                "ETH_USDT": ("ethereum", "ether", "eth"),
            }.get(context.symbol.upper(), (context.symbol.casefold(),) if context.symbol else ())
            symbol_match = any(term and _contains(text, term) for term in symbol_aliases)
            tagged_match = bool(explicit_tags & {market, context.symbol.casefold()})
            other_asset_terms = (
                "bitcoin", "btc", "ethereum", "ether", "eth", "solana", "sol",
                "ripple", "xrp", "bnb", "binance coin", "cardano", "ada",
                "dogecoin", "doge", "avalanche", "avax", "polkadot", "dot",
                "chainlink", "link", "tron", "trx",
            )
            other_asset_match = any(
                term not in symbol_aliases and _contains(text, term)
                for term in other_asset_terms
            )
            asset_conflict = other_asset_match and not symbol_match and not tagged_match
            market_match = market_match and not asset_conflict
            crypto_venue_risk = any(_contains(text, term) for term in (
                "trading halted", "withdrawals suspended", "deposit suspended",
                "exchange outage", "wallet maintenance", "trading suspension",
                "security incident",
            ))
            category_match = (
                market == "crypto" and (
                    any(c in categories for c in ("regulation", "security", "monetary_policy", "macro"))
                    or ("crypto_market" in categories and (market_match or symbol_match or tagged_match))
                    or ("exchange" in categories and (market_match or symbol_match))
                    or crypto_venue_risk
                )
                or market in {"fx", "forex"} and any(c in categories for c in ("fx", "monetary_policy", "macro", "regulation"))
                or market in {"equities", "us_equities"} and any(c in categories for c in ("equities", "monetary_policy", "macro", "regulation"))
                or market in {"iran_equities", "iran_stocks"} and any(c in categories for c in ("equities", "macro", "regulation"))
                or market in {"commodities", "metals"} and any(c in categories for c in ("macro", "commodities"))
            )
            relevance = 0.15 + (0.40 if market_match else 0) + (0.25 if symbol_match else 0) + (0.20 if category_match else 0) + (0.25 if tagged_match else 0)
            relevance = min(1.0, relevance)
            if relevance < self.min_relevance:
                irrelevant_count += 1
                continue
            positive = sum(1 for term in _POSITIVE if _contains(text, term))
            negative = sum(1 for term in _NEGATIVE if _contains(text, term))
            bias = "positive" if positive > negative else "negative" if negative > positive else "mixed_or_unknown"
            directional_confidence = min(0.65, abs(positive - negative) * 0.12) if positive != negative else 0.0
            title_has_high_impact = any(_contains(title_text, term) for term in _HIGH_IMPACT)
            impact = 0.20 + min(0.45, len(categories) * 0.10) + (0.40 if title_has_high_impact else 0)
            impact = min(1.0, impact)
            age_minutes = (now - published).total_seconds() / 60 if published else None
            freshness = "unknown" if age_minutes is None else "future_timestamp" if age_minutes < 0 else "fresh" if age_minutes <= 180 else "recent"
            caveats = []
            if age_minutes is None:
                caveats.append("publication_time_unverified")
            if age_minutes is not None and age_minutes < 0:
                caveats.append("publication_time_in_future")
            if not item.url:
                caveats.append("source_url_missing")
            if bias == "mixed_or_unknown":
                caveats.append("direction_not_established_by_rules")
            if not market_match and not symbol_match and not tagged_match:
                caveats.append("market_relevance_is_category_based")
            if item.source.strip().casefold() in {"unknown", ""}:
                caveats.append("source_identity_unverified")
            ai_summary = "ai summary" in item.content_label.casefold() or "rewritten by ai" in item.content_label.casefold()
            if ai_summary:
                caveats.append("secondary_ai_summary")
            confidence = min(0.95, 0.20 + 0.35 * relevance + 0.25 * impact + directional_confidence)
            if ai_summary:
                confidence = min(confidence, 0.70)
                impact = min(impact, 0.60)
            reasons = []
            if market_match: reasons.append("market_keyword_match")
            if symbol_match: reasons.append("symbol_keyword_match")
            if category_match: reasons.append("market_relevant_category")
            if tagged_match: reasons.append("explicit_market_tag")
            if title_has_high_impact: reasons.append("high_impact_language")
            findings.append(NewsFinding(
                item_id=key, title=item.title.strip(),
                source=(item.publisher + " · AI summary via InvestIn.News" if ai_summary and item.publisher
                        else item.publisher or item.source), url=item.url,
                published_at=_iso(published) if published else "",
                age_minutes=round(age_minutes, 1) if age_minutes is not None else None,
                relevance=round(relevance, 3), impact=round(impact, 3), directional_bias=bias,
                confidence=round(confidence, 3), categories=categories, matched_terms=matched[:20],
                reasons=tuple(reasons), freshness=freshness, caveats=tuple(caveats),
                interpretation=build_news_item_interpretation_v1(
                    title=item.title.strip(),
                    context={"market": context.market, "symbol": context.symbol,
                             "venue": context.venue, "timeframe": context.timeframe},
                    categories=categories, directional_bias=bias, impact=impact,
                    confidence=confidence, freshness=freshness,
                    caveats=tuple(caveats), reasons=tuple(reasons),
                )))

        findings.sort(key=lambda f: (f.impact * f.relevance, f.confidence, f.published_at), reverse=True)
        findings = findings[:self.max_findings]
        high_impact = [f for f in findings if f.impact >= self.high_impact_threshold and f.relevance >= 0.45]
        # Old high-impact headlines remain visible as context, but cannot veto a
        # current setup indefinitely. A hard confirmation veto requires a
        # verified publication timestamp inside the explicit 3-hour window.
        confirmation_required = [
            f for f in high_impact
            if (
                f.freshness == "unknown"
                or (
                    f.freshness == "fresh"
                    and f.age_minutes is not None
                    and 0 <= f.age_minutes <= HIGH_IMPACT_CONFIRMATION_WINDOW_MINUTES
                )
            )
        ]
        cluster_rows = {}
        for finding in high_impact:
            cluster_id = _event_cluster_key(finding.title, finding.item_id, finding.published_at)
            row = cluster_rows.setdefault(cluster_id, {"event_id": cluster_id, "item_count": 0, "sources": set(), "item_ids": set()})
            row["item_count"] += 1
            row["sources"].add(finding.source)
            row["item_ids"].add(finding.item_id)
        high_impact_clusters = [
            {"event_id": key, "item_count": row["item_count"], "source_count": len(row["sources"]),
             "sources": sorted(row["sources"]), "item_ids": sorted(row["item_ids"])}
            for key, row in sorted(cluster_rows.items())
        ]
        event_cluster_assignments = [
            {"item_id": finding.item_id, "event_cluster_id": _event_cluster_key(finding.title, finding.item_id, finding.published_at)}
            for finding in findings
        ]
        implications = []
        if confirmation_required:
            implications.append(f"{len(confirmation_required)} fresh high-impact item(s) require a confirmation check inside the {HIGH_IMPACT_CONFIRMATION_WINDOW_MINUTES}-minute window.")
        elif high_impact:
            implications.append("Older high-impact headlines remain context only; they do not hard-veto a new setup without fresh event evidence.")
        if any("security" in f.categories or "exchange" in f.categories for f in high_impact):
            implications.append("Check venue/asset operational risk and liquidity before considering any signal.")
        if any("monetary_policy" in f.categories or "macro" in f.categories for f in high_impact):
            implications.append("Re-check volatility and spread around macro-event windows; news alone does not set direction.")
        if source_failures:
            implications.append("News coverage is incomplete because one or more configured sources failed.")
        if not findings:
            implications.append("No sufficiently recent, parseable news items were available for this context.")

        veto_flags = []
        if source_failures: veto_flags.append("NEWS_SOURCE_COVERAGE_INCOMPLETE")
        if any(f.freshness == "future_timestamp" for f in findings): veto_flags.append("NEWS_TIMESTAMP_SUSPECT")
        if invalid_time_count: veto_flags.append("NEWS_TIMESTAMP_INVALID")
        if any(f.freshness == "unknown" for f in findings): veto_flags.append("NEWS_TIMESTAMP_UNVERIFIED")
        if any("source_identity_unverified" in f.caveats for f in findings): veto_flags.append("NEWS_SOURCE_UNVERIFIED")
        if confirmation_required: veto_flags.append("HIGH_IMPACT_NEWS_REQUIRES_CONFIRMATION")
        status = "degraded" if source_failures else "no_relevant_news" if not findings else "ok"
        headline = (f"{len(high_impact_clusters)} high-impact event cluster(s)" if high_impact_clusters else
                    "No high-impact relevant event cluster crossed the review threshold")
        summary_bits = [f"market={context.market}", f"symbol={context.symbol or 'unspecified'}",
                        f"regime={context.regime}", f"news_status={status}",
                        f"relevant_items={len(findings)}", f"high_impact_items={len(high_impact)}",
                        f"high_impact_events={len(high_impact_clusters)}",
                        "directional_claim=unconfirmed"]
        if findings:
            top = findings[0]
            summary_bits.extend((f"top_item={top.title[:180]}", f"top_bias={top.directional_bias}"))
        summary_bits.append("recommendation=confirm_with_price_volume_and_risk_gates")
        return NewsBrief(
            schema_version="hes.news_brief.v1", generated_at=_iso(now),
            context={"market": context.market, "symbol": context.symbol, "regime": context.regime,
                     "timeframe": context.timeframe, "venue": context.venue},
            status=status, headline=headline, findings=tuple(findings),
            market_implications=tuple(implications),
            mother_agent_summary="; ".join(summary_bits),
            suggested_action="NO_TRADE_PENDING_CONFIRMATION" if veto_flags else "CONTEXT_ONLY",
            veto_flags=tuple(veto_flags),
            provenance={"method": "deterministic_keyword_rules_v1", "sources_seen": len(candidates),
                        "items_returned": len(findings), "stale_items_dropped": stale_count,
                        "irrelevant_items_dropped": irrelevant_count,
                        "invalid_timestamps": invalid_time_count, "source_failures": list(source_failures),
                        "source_evidence": list(source_evidence.values()),
                        "high_impact_item_count": len(high_impact),
                        "high_impact_event_count": len(high_impact_clusters),
                        "high_impact_event_clusters": high_impact_clusters,
                        "event_cluster_assignments": event_cluster_assignments,
                        "scores_are_probabilities": False, "news_alone_can_authorize_trade": False},
        )