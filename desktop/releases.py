"""One optional, bounded GitHub lookup. No credentials, redirects or updater."""
from http.client import HTTPSConnection, HTTPException
import json
from queue import SimpleQueue
import re
import ssl
from threading import Thread

from PySide6.QtCore import QObject, QTimer, Signal
from results import VERSION

HOST = "api.github.com"
PATH = "/repos/MichaelWalshe34/PC-Health-Desk/releases/latest"
PUBLIC = "https://github.com/MichaelWalshe34/PC-Health-Desk/releases/latest"
LIMIT = 512 * 1024


def version_tuple(text):
    if not isinstance(text, str) or not re.fullmatch(r"v?[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}", text):
        raise ValueError
    return tuple(map(int, text.removeprefix("v").split(".")))


def parse(body):
    if len(body) > LIMIT:
        raise ValueError
    data = json.loads(body)
    if not isinstance(data, dict) or data.get("draft") is not False or data.get("prerelease") is not False:
        raise ValueError
    tag = data.get("tag_name")
    return tag if version_tuple(tag) > version_tuple(VERSION) else ""


def fetch():
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    connection = HTTPSConnection(HOST, timeout=6, context=context)
    try:
        connection.request("GET", PATH, headers={"User-Agent": "PC-Health-Desk",
                                                "Accept": "application/vnd.github+json"})
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError
        return parse(response.read(LIMIT + 1))
    finally:
        connection.close()


def lookup(queue):
    try:
        queue.put(fetch())
    except (OSError, HTTPException, ValueError, RecursionError, OverflowError):
        queue.put(None)


class ReleaseCheck(QObject):
    changed = Signal()

    def __init__(self, parent):
        super().__init__(parent)
        self.status = "No check requested."
        self.available = ""
        self.queue = None
        self.timer = QTimer(self)
        self.timer.setInterval(100)
        self.timer.timeout.connect(self.poll)
        self.repeat = QTimer(self)
        self.repeat.setInterval(6 * 60 * 60 * 1000)
        self.repeat.timeout.connect(self.start)

    def start(self):
        if self.queue is not None:
            return
        self.queue = SimpleQueue()
        self.remaining = 120
        self.status = "Checking the latest public release…"
        self.changed.emit()
        Thread(target=lookup, args=(self.queue,), daemon=True).start()
        self.timer.start()

    def poll(self):
        self.remaining -= 1
        if self.queue.empty() and self.remaining:
            return
        tag = self.queue.get() if not self.queue.empty() else None
        self.queue = None
        self.timer.stop()
        if tag is None:
            self.status = "Check unavailable. Try again later."
        elif tag:
            self.available = tag
            self.status = f"PC Health Desk {tag} is available."
        else:
            self.available = ""
            self.status = "No newer stable version found."
        self.changed.emit()
