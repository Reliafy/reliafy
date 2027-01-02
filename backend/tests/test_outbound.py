"""Requests to an address someone gave us (backend/services/outbound.py): what's
refused when it's saved and again when it's sent, and the limits on an answer.
The sending tests run a local HTTPS server; nothing leaves the machine."""

import socket
import ssl
import threading
import time

import pytest

from backend.services import outbound
from backend.tests.test_oauth_cimd_limits import HOST, _self_signed


@pytest.mark.parametrize("ip", [
    "10.0.0.1", "172.16.5.4", "192.168.1.1", "127.0.0.1", "169.254.169.254", "100.64.0.1", "0.0.0.0", "224.0.0.1",
    "255.255.255.255", "192.0.2.1", "198.18.0.1", "::1", "::", "fe80::1", "fe80::1%eth0", "fc00::1", "ff02::1",
    "::ffff:10.0.0.1", "::ffff:127.0.0.1", "64:ff9b::a9fe:a9fe", "2002:7f00:1::", "2001:0:4136:e378:8000:63bf:3fff:fdd2",
    "fec0::1", "feff:ffff::1", "192.88.99.1", "192.88.99.255", "::ffff:192.88.99.1"])
def test_addresses_that_arent_public(ip):
    assert outbound.public_ip(ip) is False


@pytest.mark.parametrize("ip", ["8.8.8.8", "93.184.216.34", "192.88.98.1", "192.88.100.1", "2606:4700:4700::1111", "::ffff:8.8.8.8"])
def test_public_addresses(ip):
    assert outbound.public_ip(ip) is True


@pytest.mark.parametrize("url, why", [
    ("", "Give the address"), (None, "Give the address"), ("http://example.com/hook", "must start https"),
    ("ftp://example.com", "must start https"), ("example.com/hook", "must start https"),
    ("https://", "can read"), ("https://user:pw@example.com/", "user name and password"),
    ("https://example.com/#here", "Leave out the #"), ("https://exa mple.com/", "a space"),
    ("https://example.com\\@10.0.0.1/", "a character"), ("https://example.com/\r\nX: y", "a character"),
    ("https://example.com:99999/", "can read"), ("https://" + "a" * 2100, "2,000"),
    ("https://localhost/hook", "public internet"), ("https://tool.localhost/", "public internet"),
    ("https://db.internal/", "public internet"), ("https://intranet/", "public internet"),
    ("https://10.0.0.8/", "public internet"), ("https://127.0.0.1:8443/", "public internet"),
    ("https://[::1]/", "public internet"), ("https://[::ffff:192.168.0.1]/", "public internet"),
    ("https://2130706433/", "public internet"), ("https://127.1/", "public internet"),
    ("https://0x7f.1/", "public internet"), ("https://0x7f.0.0.0x1/", "public internet"),
    ("https://tool.example.0x1/", "public internet"), ("https://0177.0.0.01./", "public internet")])
def test_addresses_refused_as_written(url, why):
    with pytest.raises(outbound.Refused, match=why):
        outbound.clean_url(url)


def test_an_address_is_tidied():
    assert outbound.clean_url("  https://Example.COM./Hook?key=A  ") == "https://example.com/Hook?key=A"
    assert outbound.clean_url("https://example.com") == "https://example.com/"
    assert outbound.clean_url("https://example.com:443/a") == "https://example.com/a"
    assert outbound.clean_url("https://example.com:8443/a") == "https://example.com:8443/a"
    assert outbound.clean_url("https://bücher.example/") == "https://xn--bcher-kva.example/"
    assert outbound.clean_url("https://1.2.tools4u.example/") == "https://1.2.tools4u.example/"  # digits before the last part


def _answers(monkeypatch, *ips):
    monkeypatch.setattr(outbound.socket, "getaddrinfo", lambda host, port, **kw: [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port)) for ip in ips])


def test_a_name_is_looked_up_when_its_saved(monkeypatch):
    _answers(monkeypatch, "93.184.216.34")
    assert outbound.check("https://tool.example/hook") == "https://tool.example/hook"
    # Any one address that isn't public refuses the name.
    _answers(monkeypatch, "93.184.216.34", "10.0.0.5")
    with pytest.raises(outbound.Refused, match="public internet") as err:
        outbound.check("https://tool.example/hook")
    assert "10.0.0.5" not in str(err.value)

    def unknown(*a, **kw):
        raise socket.gaierror(-2, "Name or service not known")
    monkeypatch.setattr(outbound.socket, "getaddrinfo", unknown)
    with pytest.raises(outbound.Refused, match="couldn't be found"):
        outbound.check("https://nowhere.example/hook")

    monkeypatch.setattr(outbound, "LOOKUP_DEADLINE", 0.2)
    monkeypatch.setattr(outbound.socket, "getaddrinfo", lambda *a, **kw: time.sleep(1) or [])
    with pytest.raises(outbound.Refused, match="took too long"):
        outbound.check("https://slow.example/hook")


def test_a_name_is_looked_up_again_when_its_sent(monkeypatch):
    _answers(monkeypatch, "93.184.216.34")
    url = outbound.check("https://tool.example/hook")
    _answers(monkeypatch, "192.168.0.7")
    with pytest.raises(outbound.Refused, match="public internet"):
        outbound.post(url, b"{}", {})


@pytest.fixture()
def server(tmp_path, monkeypatch):
    """A local HTTPS server that keeps what it was sent and answers ``reply``. The lookup
    gives its address, which the rules would otherwise refuse."""
    import httpx

    cert, key = _self_signed(tmp_path)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    sock.listen(5)
    kept = {"requests": [], "reply": b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok", "wait": 0.0, "body": 2}

    def serve():
        while True:
            try:
                raw, _ = sock.accept()
            except OSError:
                return
            try:
                with context.wrap_socket(raw, server_side=True) as conn:
                    got = b""
                    while b"\r\n\r\n" not in got or len(got.split(b"\r\n\r\n", 1)[1]) < kept["body"]:
                        piece = conn.recv(65536)
                        if not piece:
                            break
                        got += piece
                    kept["requests"].append(got)
                    time.sleep(kept["wait"])
                    conn.sendall(kept["reply"])
            except OSError:
                pass

    threading.Thread(target=serve, daemon=True).start()
    trusting = ssl.create_default_context(cafile=cert)
    real = httpx.AsyncClient
    monkeypatch.setattr("httpx.AsyncClient", lambda **kw: real(verify=trusting, **kw))
    monkeypatch.setattr(outbound, "resolve_public", lambda host, port: ["127.0.0.1"])
    kept["url"] = f"https://{HOST}:{sock.getsockname()[1]}/hook?a=1"
    yield kept
    sock.close()


def test_a_post_arrives_under_the_hosts_own_name(server):
    server["body"] = len(b'{"a":1}')
    reply = outbound.post(server["url"], b'{"a":1}', {"X-One": "1"})
    assert (reply.status, reply.excerpt) == (200, "ok") and reply.ms >= 0
    [sent] = server["requests"]
    assert sent.startswith(b"POST /hook?a=1 HTTP/1.1\r\n") and sent.endswith(b'\r\n\r\n{"a":1}')
    assert f"host: {HOST}:".encode() in sent.lower() and b"x-one: 1" in sent.lower()


def test_a_redirect_is_an_answer_and_isnt_followed(server):
    server["reply"] = (b"HTTP/1.1 302 Found\r\nLocation: https://169.254.169.254/latest\r\n"
                       b"Content-Length: 0\r\n\r\n")
    assert outbound.post(server["url"], b"{}", {}).status == 302
    assert len(server["requests"]) == 1


def test_only_the_start_of_an_answer_is_read(server):
    server["reply"] = b"HTTP/1.1 500 Oops\r\nContent-Length: 9000000\r\n\r\n" + b"a\x00\r\n<b>" * 2000
    reply = outbound.post(server["url"], b"{}", {})
    assert reply.status == 500 and len(reply.excerpt) <= 300
    assert "\n" not in reply.excerpt and "\x00" not in reply.excerpt


def test_a_request_has_a_deadline(server, monkeypatch):
    monkeypatch.setattr(outbound, "DEADLINE", 0.4)
    server["wait"] = 2.0
    started = time.monotonic()
    with pytest.raises(outbound.SendError, match="No answer within"):
        outbound.post(server["url"], b"{}", {})
    assert time.monotonic() - started < 1.5


def test_no_connection_and_a_bad_certificate_say_so(server, monkeypatch):
    url = server["url"]
    monkeypatch.setattr(outbound, "resolve_public", lambda host, port: ["127.0.0.1"])
    with pytest.raises(outbound.SendError, match="certificate"):
        outbound.post(url.replace(HOST, "other.example"), b"{}", {})
    free = socket.socket()
    free.bind(("127.0.0.1", 0))
    port = free.getsockname()[1]
    free.close()
    with pytest.raises(outbound.SendError, match="Couldn't connect"):
        outbound.post(f"https://{HOST}:{port}/", b"{}", {})
