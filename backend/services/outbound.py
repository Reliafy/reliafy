"""HTTPS requests to an address someone gave us (a webhook's).

The rules, the same whether an address is being saved or sent to:

* ``https`` only, on a host on the public internet: every address the host's
  name gives must be public (:func:`public_ip`), or the request isn't made.
* The name is looked up again for every request, and the connection goes to
  the address that was checked, with the certificate checked against the name.
* Redirects are never followed. One is an ordinary answer for the caller to
  read as a failure: the final address is the one to save.
* A request has :data:`DEADLINE` seconds in all, lookup included, and at most
  :data:`MAX_REPLY_BYTES` of the answer is read.
* The machine's proxy settings aren't used.

:func:`post` raises :class:`Refused` for an address that breaks the rules and
:class:`SendError` when no answer came. Neither message names an address the
host resolved to.
"""

from __future__ import annotations

import ipaddress
import re
import socket
import time
from dataclasses import dataclass
from urllib.parse import urlsplit, urlunsplit

TIMEOUT = 5.0            # seconds, each connect, read and write
DEADLINE = 10.0          # seconds, a whole request: lookup, connect, send and answer
LOOKUP_DEADLINE = 5.0    # seconds, looking a host up when an address is saved
MAX_URL = 2000
MAX_REPLY_BYTES = 4096   # read of an answer; the rest is left unread
MAX_ADDRESSES = 3        # of a host's addresses, tried in turn when one can't be connected to

NOT_PUBLIC = "That address isn't on the public internet. Give an https address other systems can reach."
_LOCAL_NAMES = ("localhost", "local", "internal", "intranet", "lan", "home", "corp", "localdomain")
_NAT64 = ipaddress.ip_network("64:ff9b::/96")
_RELAY_6TO4 = ipaddress.ip_network("192.88.99.0/24")


class Refused(ValueError):
    """An address requests aren't sent to. The message is for whoever gave it."""


class SendError(Exception):
    """No answer came: the message says why, in a few words."""


@dataclass(frozen=True)
class Reply:
    status: int
    ms: int
    excerpt: str


def _stands_for(addr: ipaddress.IPv6Address) -> ipaddress.IPv4Address | None:
    """The IPv4 address an IPv6 one is another way of writing (mapped, NAT64)."""
    if addr in _NAT64:
        return ipaddress.IPv4Address(int(addr) & 0xFFFFFFFF)
    return addr.ipv4_mapped


def public_ip(ip: str) -> bool:
    """Whether an IP address is on the public internet. ``ValueError`` when
    ``ip`` isn't an address at all."""
    addr = ipaddress.ip_address(ip.split("%", 1)[0])
    if isinstance(addr, ipaddress.IPv6Address):
        if addr.sixtofour is not None or addr.teredo is not None or addr.is_site_local:
            return False  # tunnels to an IPv4 address, and a site's own: retired, and never a web address
        addr = _stands_for(addr) or addr
    if addr in _RELAY_6TO4:
        return False  # retired with the tunnels it was for
    return addr.is_global and not (addr.is_multicast or addr.is_reserved or addr.is_loopback
                                   or addr.is_link_local or addr.is_private or addr.is_unspecified)


def clean_url(url) -> str:
    """The address as it will be used, or :class:`Refused` with what to change.
    Looks nothing up: :func:`check` does."""
    text = url.strip() if isinstance(url, str) else ""
    if not text:
        raise Refused("Give the address to send to, starting https://.")
    if len(text) > MAX_URL:
        raise Refused(f"The address is over {MAX_URL:,} characters.")
    if re.search(r"[\s\\\x00-\x1f\x7f]", text):
        raise Refused("The address has a space or a character an address can't have.")
    try:
        p = urlsplit(text)
        port = p.port
    except ValueError:
        raise Refused("That isn't an address the app can read. It should look like https://example.com/hook.") from None
    if p.scheme.lower() != "https":
        raise Refused("The address must start https://.")
    if p.username is not None or p.password is not None:
        raise Refused("Leave the user name and password out of the address.")
    if p.fragment or "#" in text:
        raise Refused("Leave out the # and what follows it.")
    host = (p.hostname or "").rstrip(".").lower()
    if not host:
        raise Refused("That isn't an address the app can read. It should look like https://example.com/hook.")
    try:
        if not public_ip(host):
            raise Refused(NOT_PUBLIC)
        name = f"[{host}]" if ":" in host else host
    except Refused:
        raise
    except ValueError:  # a name, not an IP address
        try:
            name = host.encode("idna").decode("ascii")
        except UnicodeError:
            raise Refused("The address's host name isn't valid.") from None
        last = name.rsplit(".", 1)[-1]
        # No top-level domain starts with a digit: that's an IP address written another way (0x7f.1).
        if "." not in name or last in _LOCAL_NAMES or last[:1].isdigit():
            raise Refused(NOT_PUBLIC) from None
    if port == 0:
        raise Refused("The address's port isn't valid.")
    netloc = name if port in (None, 443) else f"{name}:{port}"
    return urlunsplit(("https", netloc, p.path or "/", p.query, ""))


def _lookup(host: str, port: int) -> list[str]:
    """The addresses a host's name gives."""
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        raise SendError("The host name couldn't be found.") from None
    return list(dict.fromkeys(str(info[4][0]) for info in infos))


def resolve_public(host: str, port: int) -> list[str]:
    """The host's addresses: :class:`Refused` if any of them isn't public."""
    ips = _lookup(host, port)
    if not ips:
        raise SendError("The host name couldn't be found.")
    if not all(public_ip(ip) for ip in ips):
        raise Refused(NOT_PUBLIC)
    return ips


def _host_port(url: str) -> tuple[str, int]:
    p = urlsplit(url)
    return p.hostname or "", p.port or 443


def check(url) -> str:
    """An address about to be saved: read, looked up and checked. The address as
    it will be used, or :class:`Refused` with what to change."""
    import anyio

    cleaned = clean_url(url)
    host, port = _host_port(cleaned)

    async def look() -> None:
        with anyio.fail_after(LOOKUP_DEADLINE):
            await anyio.to_thread.run_sync(resolve_public, host, port, abandon_on_cancel=True)
    try:
        anyio.run(look)
    except TimeoutError:
        raise Refused("Looking up the address's host took too long. Check it and try again.") from None
    except SendError as err:
        raise Refused(f"{err} Check the address.") from None
    return cleaned


def _excerpt(raw: bytes, length: int = 300) -> str:
    """The start of an answer as one line of plain text."""
    text = raw.decode("utf-8", errors="replace")
    return " ".join("".join(c if c.isprintable() else " " for c in text).split())[:length]


def post(url: str, body: bytes, headers: dict[str, str]) -> Reply:
    """POST ``body`` to ``url`` under this module's rules. Any answer is a
    :class:`Reply`, whatever its status."""
    import anyio

    started = time.monotonic()
    try:
        status, raw = anyio.run(_post, clean_url(url), body, headers)
    except TimeoutError:
        raise SendError(f"No answer within {DEADLINE:g} seconds.") from None
    return Reply(status, int((time.monotonic() - started) * 1000), _excerpt(raw))


async def _post(url: str, body: bytes, headers: dict[str, str]) -> tuple[int, bytes]:
    import anyio
    import httpx

    p = urlsplit(url)
    host, port = _host_port(url)
    send = {**headers, "Host": p.netloc, "Accept-Encoding": "identity"}
    with anyio.fail_after(DEADLINE):
        # getaddrinfo can't be cancelled: the deadline abandons a slow lookup.
        ips = await anyio.to_thread.run_sync(resolve_public, host, port, abandon_on_cancel=True)
        ips = ips[:MAX_ADDRESSES]
        async with httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=False, trust_env=False) as client:
            for n, ip in enumerate(ips, start=1):
                pinned = urlunsplit(("https", f"[{ip}]:{port}" if ":" in ip else f"{ip}:{port}", p.path, p.query, ""))
                try:
                    async with client.stream("POST", pinned, content=body, headers=send,
                                             extensions={"sni_hostname": host}) as resp:
                        raw = b""
                        async for chunk in resp.aiter_raw():
                            raw += chunk
                            if len(raw) >= MAX_REPLY_BYTES:
                                break
                        return resp.status_code, raw[:MAX_REPLY_BYTES]
                except (httpx.ConnectError, httpx.ConnectTimeout) as err:
                    if n == len(ips):
                        raise SendError(_connect_words(err)) from None
                except httpx.TimeoutException:
                    raise SendError(f"No answer within {TIMEOUT:g} seconds.") from None
                except httpx.HTTPError:
                    raise SendError("The connection broke before an answer came.") from None
    raise SendError("Couldn't connect.")


def _connect_words(err: Exception) -> str:
    if "CERTIFICATE" in str(err).upper():
        return "The host's certificate couldn't be checked: it's expired, self-signed or for another name."
    return "Couldn't connect to the host."
