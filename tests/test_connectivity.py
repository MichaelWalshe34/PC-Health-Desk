"""No external contacts. All name resolution, TLS, TCP and echo calls are mocked."""
from datetime import datetime
from ipaddress import IPv4Address
import json
from pathlib import Path
import ssl
import unittest
from unittest.mock import MagicMock, call, patch

from checks import connectivity as net
from windows_data import Query

SCAN = datetime.fromisoformat("2026-12-12T12:00:00Z")
ROWS = json.loads((Path(__file__).parent / "fixtures" / "connectivity.json").read_text(encoding="utf-8"))
ADDRESS = IPv4Address("192.0.2.1")  # Documentation only, never connected.


def check(rows):
    return net.interpret(Query(rows), SCAN)


class ConnectivityTests(unittest.TestCase):
    def test_refusal_or_missing_permission_never_runs_transport(self):
        with patch.object(net, "probe") as probe, patch.object(net.ssl, "SSLContext") as tls:
            for approval in (False, None, 1, "yes"):
                result = net.run(SCAN, approved=approval)
                self.assertEqual(result.coverage, "Not applicable")
                self.assertIsNone(result.severity)
            self.assertEqual(net.run(SCAN).coverage, "Not applicable")
            probe.assert_not_called()
            tls.assert_not_called()

    def test_only_expected_sites_once_with_permission(self):
        with patch.object(net, "probe", side_effect=ROWS) as probe, \
                patch.object(net.ssl, "SSLContext") as tls:
            result = net.run(SCAN, approved=True)
            tls.assert_called_once_with(ssl.PROTOCOL_TLS_CLIENT)
            tls.return_value.load_default_certs.assert_called_once_with()
            self.assertEqual(probe.call_args_list, [call(host, tls.return_value) for host in net.TARGETS])
            self.assertEqual(result.coverage, "Complete")
            self.assertEqual(result.severity, "OK")
            self.assertIn("No reply", str(result.tables))
            self.assertIn("HTTP 302", str(result.tables))
        with patch.object(net, "resolve") as resolve:
            with self.assertRaises(ValueError):
                net.probe("other.invalid", MagicMock())
            resolve.assert_not_called()

    def test_skip_private_nonroutable_or_multicast(self):
        addresses = ["127.0.0.1", "10.0.0.1", "169.254.1.1", "192.0.2.4", "224.0.0.1", "100.64.0.1"]
        records = [(None, None, None, None, (ip, 443)) for ip in addresses]
        with patch.object(net.socket, "getaddrinfo", return_value=records) as lookup, \
                patch.object(net, "https_head") as web, patch.object(net, "ping") as ping:
            row = net.probe(net.TARGETS[0], MagicMock())
            self.assertEqual(row["dns"], "no_public")
            lookup.assert_called_once_with(net.TARGETS[0] + ".", 443, net.socket.AF_INET, net.socket.SOCK_STREAM)
            web.assert_not_called()
            ping.assert_not_called()
            for ip in addresses:
                self.assertNotIn(ip, str(row))

    def test_resolver_failure_and_late_lookup(self):
        with patch.object(net.socket, "getaddrinfo", side_effect=OSError("private")):
            self.assertEqual(net.resolve(net.TARGETS[1]), ("failed", None))
        with patch.object(net, "Thread"), patch.object(net, "DNS_SECONDS", 0):
            self.assertEqual(net.resolve(net.TARGETS[1]), ("timeout", None))

    def test_tls_pinned_address_no_redirect_or_credentials(self):
        tls = MagicMock()
        stream = tls.wrap_socket.return_value.__enter__.return_value
        stream.recv.side_effect = [b"HTTP/1.", b"1 302 Found\r\nLocation: https://other.invalid/\r\n"]
        with patch.object(net.socket, "socket") as tcp:
            code = net.https_head(net.TARGETS[0], ADDRESS, tls)
            self.assertEqual(code, 302)
            raw = tcp.return_value.__enter__.return_value
            raw.connect.assert_called_once_with((str(ADDRESS), 443))
            tls.wrap_socket.assert_called_once_with(raw, server_hostname=net.TARGETS[0])
            stream.sendall.assert_called_once_with(
                b"HEAD / HTTP/1.1\r\nHost: www.microsoft.com\r\nConnection: close\r\n\r\n")
            self.assertLessEqual(raw.settimeout.call_args.args[0], net.HTTPS_SECONDS)
            self.assertLessEqual(stream.settimeout.call_args.args[0], net.HTTPS_SECONDS)

    def test_transport_failures_preserve_separate_echo(self):
        for error, expected in ((TimeoutError(), "timeout"), (OSError(), "failed"),
                                (ssl.SSLError("private"), "tls"), (PermissionError(), "denied")):
            with patch.object(net, "resolve", return_value=("ok", ADDRESS)), \
                    patch.object(net, "https_head", side_effect=error), \
                    patch.object(net, "ping", return_value=23) as ping:
                row = net.probe(net.TARGETS[1], MagicMock())
                ping.assert_called_once_with(ADDRESS)
                self.assertEqual(row["https"], expected)
                self.assertEqual(row["ping"], 23)
                self.assertNotIn(str(ADDRESS), str(row))

    def test_windows_echo_mock_and_handle_cleanup(self):
        def echo(handle, recipient, payload, size, options, reply, length, limit):
            self.assertEqual(limit, 1000)
            self.assertEqual(recipient, int.from_bytes(ADDRESS.packed, "little"))
            reply[1] = 0
            reply[2] = 18
            return 1
        with patch.object(net.ctypes, "WinDLL", create=True) as dll:
            api = dll.return_value
            api.IcmpCreateFile.return_value = 23
            api.IcmpSendEcho.side_effect = echo
            self.assertEqual(net.ping(ADDRESS), 18)
            api.IcmpCloseHandle.assert_called_once_with(23)
            api.IcmpSendEcho.side_effect = None
            api.IcmpSendEcho.return_value = 0
            with patch.object(net.ctypes, "get_last_error", return_value=11010, create=True):
                self.assertEqual(net.ping(ADDRESS), "no_reply")
                self.assertEqual(api.IcmpCloseHandle.call_count, 2)

    def test_echo_silence_never_means_internet_outage(self):
        result = check([dict(row, ping="no_reply") for row in ROWS])
        self.assertFalse(result.findings)
        self.assertIn("3 of 3", result.summary)
        self.assertIn("filtered", str(result.notes))

    def test_grouped_failure_and_partial_response(self):
        rows = [dict(row, https="timeout", ping="no_reply") for row in ROWS]
        result = check(rows)
        self.assertEqual(len(result.findings), 1)
        self.assertEqual(result.severity, "Warning")
        self.assertEqual(result.findings[0].confidence, "Low")
        self.assertTrue(all(vars(result.findings[0]).values()))
        result = check([ROWS[0], *rows[1:]])
        self.assertEqual(result.coverage, "Partial")
        self.assertFalse(result.findings)
        self.assertIsNone(result.severity)

    def test_dns_timeout_vs_skipped_or_denied(self):
        for code in ("no_public", "denied", "unknown"):
            result = check([dict(target=host, dns=code) for host in net.TARGETS])
            self.assertEqual(result.coverage, "Could not check")
            self.assertIsNone(result.severity)
        result = check([dict(target=host, dns="timeout") for host in net.TARGETS])
        self.assertEqual(result.severity, "Warning")
        self.assertIn("Skipped", str(result.tables))

    def test_missing_duplicate_and_untrusted_results(self):
        bad = "private <script> 192.0.2.1"
        result = check([dict(ROWS[0], target=bad), ROWS[1], ROWS[1],
                        dict(ROWS[2], https=bad, ping=bad, dns_ms=True)])
        self.assertNotIn("private", str(result))
        self.assertNotIn("192.0.2.1", str(result))
        self.assertIn("duplicate", str(result.gaps))
        self.assertEqual(result.coverage, "Partial")
        for data in [Query([]), Query([], "timeout")]:
            self.assertIsNone(net.interpret(data, SCAN).severity)
