"""One explicitly approved round of DNS, direct HTTPS and ICMP checks."""
import ctypes
from datetime import datetime
from ipaddress import IPv4Address
from queue import Empty, Queue
import socket
import ssl
from threading import Thread
from time import monotonic

from results import Check, Finding, Table
from windows_data import Query, error_text

TARGETS = ("www.microsoft.com", "www.cloudflare.com", "www.google.com")
NAME = "External connectivity"
DNS_SECONDS = 2.5
HTTPS_SECONDS = 3
PING_MS = 1000


def resolve(host):
    # getaddrinfo has no Python timeout. Only DNS runs on this daemon thread.
    # A late DNS answer can never initiate an HTTPS connection or ping.
    answers = Queue()

    def lookup():
        try:
            # A trailing dot prevents appending local DNS search suffixes.
            records = socket.getaddrinfo(host + ".", 443, socket.AF_INET, socket.SOCK_STREAM)
            for record in records:
                ip = IPv4Address(record[4][0])
                if ip.is_global and not ip.is_multicast and not ip.is_reserved:
                    answers.put(("ok", ip))
                    return
            answers.put(("no_public", None))
        except PermissionError:
            answers.put(("denied", None))
        except (OSError, ValueError):
            answers.put(("failed", None))

    Thread(target=lookup, daemon=True).start()
    try:
        return answers.get(timeout=DNS_SECONDS)
    except Empty:
        return "timeout", None


def https_head(host, address, context):
    """Pin the resolved address. Authenticate the original host using TLS."""
    deadline = monotonic() + HTTPS_SECONDS

    def remaining():
        seconds = deadline - monotonic()
        if seconds <= 0:
            raise TimeoutError
        return seconds

    # Direct sockets avoid proxy discovery, redirects, credentials and retries.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as raw:
        raw.settimeout(remaining())
        raw.connect((str(address), 443))
        raw.settimeout(remaining())
        with context.wrap_socket(raw, server_hostname=host) as secure:
            secure.settimeout(remaining())
            request = f"HEAD / HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n\r\n"
            secure.sendall(request.encode("ascii"))
            # Only keep the numeric status. Never follow Location or save headers.
            line = b""
            while b"\r\n" not in line and len(line) < 512:
                secure.settimeout(remaining())
                block = secure.recv(512)
                if not block:
                    break
                line += block
            fields = line.split(b"\r\n", 1)[0].split()
            if (len(fields) >= 2 and fields[0] in (b"HTTP/1.0", b"HTTP/1.1")
                    and len(fields[1]) == 3 and fields[1].isdigit() and 100 <= int(fields[1]) <= 599):
                return int(fields[1])
            return "failed"


def ping(address):
    """Send one Windows echo request to the same IPv4 address. No reverse DNS."""
    api = ctypes.WinDLL("iphlpapi.dll", use_last_error=True, winmode=0x800)  # System32 only
    pointer, dword = ctypes.c_void_p, ctypes.c_uint32
    api.IcmpCreateFile.restype = pointer
    api.IcmpCloseHandle.argtypes = [pointer]
    api.IcmpSendEcho.argtypes = [pointer, dword, pointer, ctypes.c_ushort, pointer, pointer, dword, dword]
    handle = api.IcmpCreateFile()
    if handle in (None, pointer(-1).value):
        return "denied" if ctypes.get_last_error() == 5 else "failed"
    try:
        payload = ctypes.create_string_buffer(8)
        # The first three DWORDs of ICMP_ECHO_REPLY are address, status and time.
        reply = (dword * 32)()
        destination = int.from_bytes(address.packed, "little")
        count = api.IcmpSendEcho(handle, destination, payload, 8, None, reply,
                                 ctypes.sizeof(reply), PING_MS)
        status = reply[1] if count else ctypes.get_last_error()
        if count and status == 0:
            return reply[2]
        if status == 11010:  # IP_REQ_TIMED_OUT
            return "no_reply"
        return "denied" if status == 5 else "failed"
    finally:
        api.IcmpCloseHandle(handle)


def probe(host, context):
    if host not in TARGETS:
        raise ValueError("Unexpected connectivity destination.")
    start = monotonic()
    dns, address = resolve(host)
    row = {"target": host, "dns": dns, "dns_ms": round((monotonic() - start) * 1000)}
    if dns != "ok":
        return row
    start = monotonic()
    try:
        row["https"] = https_head(host, address, context)
        row["https_ms"] = round((monotonic() - start) * 1000)
    except ssl.SSLError:
        row["https"] = "tls"
    except PermissionError:
        row["https"] = "denied"
    except TimeoutError:
        row["https"] = "timeout"
    except OSError:
        row["https"] = "failed"
    try:
        row["ping"] = ping(address)
    except (OSError, AttributeError):
        row["ping"] = "failed"
    return row


def run(scan_time: datetime, *, approved=False) -> Check:
    if approved is not True:
        return Check(NAME, "Skipped. No external connection was attempted.", "Not applicable")
    # PROTOCOL_TLS_CLIENT requires certificate and hostname validation. Avoid
    # the optional SSLKEYLOGFILE side effect of create_default_context().
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    return interpret(Query([probe(host, context) for host in TARGETS]), scan_time)


def milliseconds(value):
    if type(value) is int and 0 <= value < 60_000:
        return f"{value} ms"
    return "Unknown"


def interpret(data: Query, scan_time: datetime) -> Check:
    table = Table("External checks · one attempt each", ["Destination", "DNS", "HTTPS HEAD", "ICMP"], [])
    gaps, findings = [], []
    reached = failed = valid = 0
    if data.error:
        gaps.append("Connectivity · " + error_text(data.error))
    for host in TARGETS:
        matches = [r for r in data.rows if r.get("target") == host]
        if len(matches) != 1:
            if not data.error:
                gaps.append(f"{host} · Missing or duplicate test result.")
            continue
        row = matches[0]
        dns = row.get("dns")
        if dns != "ok":
            label = {"timeout": "Timed out", "failed": "Resolution failed",
                     "denied": "Access denied", "no_public": "No public IPv4 address"}.get(str(dns), "Unknown")
            table.rows.append([host, label, "Skipped", "Skipped"])
            gaps.append(f"{host} · DNS · {label}. HTTPS and ICMP skipped.")
            if dns in ("timeout", "failed"):
                valid += 1
                failed += 1
            continue
        valid += 1
        dns_time = milliseconds(row.get("dns_ms"))
        if dns_time == "Unknown":
            gaps.append(f"{host} · DNS timing unavailable.")
        status = row.get("https")
        if type(status) is int and 100 <= status <= 599:
            reached += 1
            duration = milliseconds(row.get("https_ms"))
            web = f"HTTP {status} · {duration}"
            if duration == "Unknown":
                gaps.append(f"{host} · HTTPS timing unavailable.")
        else:
            web = {"timeout": "Timed out", "failed": "Connection failed", "denied": "Access denied",
                   "tls": "TLS failed"}.get(str(status), "Unknown")
            gaps.append(f"{host} · HTTPS · {web}.")
            if status in ("timeout", "failed", "tls"):
                failed += 1
        echo = row.get("ping")
        latency = "No reply" if echo == "no_reply" else milliseconds(echo)
        if latency == "Unknown":
            latency = "Access denied" if echo == "denied" else "Unavailable"
            gaps.append(f"{host} · ICMP · {latency}.")
        table.rows.append([host, f"Resolved · {dns_time}", web, latency])

    summary = f"HTTPS responses · {reached} of {len(TARGETS)} destinations." if valid else "No usable results."
    if failed == len(TARGETS):
        findings.append(Finding(
            "External connections need review", "DNS and HTTPS", "Warning", summary,
            "None of the three checks returned an authenticated HTTP response.",
            "DNS issues, a required proxy, network policy or a temporary connection problem could explain this.",
            "Low", "One sample of three destinations cannot establish an internet outage.",
            ["Check whether your usual sites work in a browser and whether network sign-in is required.",
             "If the issue persists, show support the failing stages and times. Leave security settings unchanged."],
            "Repeat with permission and compare DNS and HTTPS responses with normal browsing.",
            latest=scan_time,
        ))
    coverage = "Partial" if gaps else "Complete"
    if not valid:
        coverage = "Could not check"
    notes = [
        "One public IPv4 address per host via the configured resolver, which may use a cache. "
        "Direct HTTPS on port 443 includes TLS and time to the status line. Even a redirect or refusal "
        "shows a server replied. No redirect was followed.",
        "ICMP can be filtered or rate-limited. A missing echo reply alone cannot establish an outage. "
        "These single samples do not measure bandwidth. DNS, HTTPS and echo limits are 2.5 s, 3 s and 1 s.",
    ]
    return Check(NAME, summary, coverage, findings, gaps, [table] if table.rows else [], notes,
                 context_label="Limited evidence" if gaps else "")
