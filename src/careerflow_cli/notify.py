"""Lightweight OS notifications (Windows PowerShell toast, macOS osascript, Linux notify-send).

Uses stdlib subprocess only; silently returns False if notifications are unavailable.
"""
import shutil
import subprocess
import sys
from xml.sax.saxutils import escape as xml_escape


def _windows_toast_script(title: str, body: str) -> str:
    safe_title = xml_escape(title).replace("'", "''")
    safe_body = xml_escape(body).replace("'", "''")
    return (
        '[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null; '
        '[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null; '
        "$xml = New-Object Windows.Data.Xml.Dom.XmlDocument; "
        f"$xml.LoadXml('<toast><visual><binding template=\"ToastText02\">"
        f"<text id=\"1\">{safe_title}</text><text id=\"2\">{safe_body}</text>"
        "</binding></visual></toast>'); "
        "$toast = [Windows.UI.Notifications.ToastNotification]::new($xml); "
        "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('CareerFlow CLI').Show($toast)"
    )


def send_notification(title: str, body: str, *, platform: str | None = None) -> bool:
    """Display a desktop notification if supported on this OS; fail silently otherwise."""
    plat = platform or sys.platform
    clean_title = ' '.join(title.split())[:120]
    clean_body = ' '.join(body.split())[:240]
    if not clean_title and not clean_body:
        return False

    cmd: list[str]
    if plat == 'win32':
        exe = shutil.which('powershell.exe') or shutil.which('powershell')
        if not exe:
            return False
        cmd = [
            exe,
            '-NoProfile',
            '-NonInteractive',
            '-WindowStyle',
            'Hidden',
            '-Command',
            _windows_toast_script(clean_title, clean_body),
        ]
    elif plat == 'darwin':
        exe = shutil.which('osascript')
        if not exe:
            return False
        script = 'on run argv\ndisplay notification (item 2 of argv) with title (item 1 of argv)\nend run'
        cmd = [exe, '-e', script, clean_title, clean_body]
    else:
        exe = shutil.which('notify-send')
        if not exe:
            return False
        cmd = [exe, '--app-name=CareerFlow', clean_title, clean_body]

    try:
        completed = subprocess.run(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
            check=False,
        )
        return completed.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False
