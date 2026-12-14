"""One local PowerShell transport. Only fixed scripts defined by checks go here."""
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess

TIMEOUT = 25


@dataclass
class Query:
    rows: list[dict]
    error: str = ""


def error_text(error: str) -> str:
    if not isinstance(error, str):
        error = "malformed"
    return {
        "denied": "Access denied. An administrator retry may help if permitted.",
        "timeout": "The local query timed out. Try again when the PC is idle.",
        "unsupported": "This source is unavailable on this system.",
        "missing": "The requested source was not found.",
        "malformed": "Windows returned data in an unexpected format.",
    }.get(error, "The local query failed. Retry or ask support if it persists.")


# A single object and an empty pipeline must survive Windows PowerShell 5.1's
# tendency to unwrap arrays. Never send error messages or paths to the report.
PREFIX = r"""
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$WarningPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
function Get-QueryError($record) {
    if ($record.CategoryInfo.Category -eq 'PermissionDenied') { return 'denied' }
    for ($e=$record.Exception; $null -ne $e; $e=$e.InnerException) {
        if ($e -is [UnauthorizedAccessException] -or $e -is [System.Security.SecurityException] -or
            $e.HResult -in -2147024891,-2147217405 -or
            $e.StatusCode -eq 'AccessDenied' -or $e.NativeErrorCode -eq 'AccessDenied') { return 'denied' }
        if ($e -is [IO.DirectoryNotFoundException] -or $e -is [IO.FileNotFoundException] -or
            $e -is [Management.Automation.ItemNotFoundException]) { return 'missing' }
        # CIM may expose StatusCode as a number and NativeErrorCode as an enum.
        $unsupported = @('InvalidClass','NotSupported','InvalidNamespace')
        if ([string]$e.StatusCode -in $unsupported -or [string]$e.NativeErrorCode -in $unsupported) {
            return 'unsupported'
        }
    }
    return 'failed'
}
try {
    if ($env:HEALTH_SCAN_UTC) {
        $scanUtc = [DateTime]::Parse($env:HEALTH_SCAN_UTC, [Globalization.CultureInfo]::InvariantCulture,
                                     [Globalization.DateTimeStyles]::RoundtripKind).ToUniversalTime()
    }
    $data = @(& {
"""
SUFFIX = """
    })
    ConvertTo-Json -InputObject @{rows=$data;error=''} -Depth 8 -Compress
} catch {
    ConvertTo-Json -InputObject @{rows=@();error=(Get-QueryError $_)} -Compress
}
"""


def decode(output: bytes) -> Query:
    try:
        payload = json.loads(output.decode("utf-8-sig"))
        rows = payload["rows"]
        error = payload["error"]
        if (isinstance(rows, list) and all(isinstance(row, dict) for row in rows)
                and error in ("", "failed", "denied", "missing", "unsupported")):
            return Query(rows, error)
    except (UnicodeError, ValueError, TypeError, KeyError, RecursionError):
        pass
    return Query([], "malformed")


def query(script: str, scan_time: datetime | None = None) -> Query:
    if os.name != "nt":
        return Query([], "unsupported")
    system = Path(os.environ["SystemRoot"]) / "System32"
    ps = system / "WindowsPowerShell" / "v1.0"
    env = os.environ.copy()
    env["PSModulePath"] = str(ps / "Modules")
    env["HEALTH_SCAN_UTC"] = (scan_time.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
                              if scan_time else "")
    try:
        completed = subprocess.run(
            [str(ps / "powershell.exe"), "-NoLogo", "-NoProfile", "-NonInteractive",
             "-Command", PREFIX + script + SUFFIX],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            cwd=system, env=env, timeout=TIMEOUT, creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except subprocess.TimeoutExpired:
        return Query([], "timeout")
    except PermissionError:
        return Query([], "denied")
    except OSError:
        return Query([], "failed")
    if completed.returncode:
        return Query([], "failed")
    return decode(completed.stdout)
