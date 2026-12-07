"""HTTP helper that shells out to curl.

Why: the Python that ships with macOS (LibreSSL 2.8.3) fails the TLS handshake with many
modern sites (including the OpenStreetMap Overpass server). macOS's own curl handles them.
Falls back to `requests` if curl is not installed.
"""
import shutil
import subprocess
from . import USER_AGENT

_META = b"\n@@META@@"


class Resp:
    def __init__(self, status, content_type, body):
        self.status_code = status
        self.headers = {"content-type": content_type or ""}
        self.content = body
        self.encoding = "utf-8"

    @property
    def text(self):
        return self.content.decode("utf-8", errors="ignore")

    def json(self):
        import json
        return json.loads(self.text)


class HttpError(Exception):
    pass


def _curl(args, timeout, stdin=None, max_bytes=None):
    cmd = ["curl", "-sS", "-L", "--max-redirs", "5", "--max-time", str(timeout),
           "-A", USER_AGENT, "--compressed",
           "-w", "\n@@META@@%{http_code}|%{content_type}", "-o", "-"] + args
    try:
        p = subprocess.run(cmd, input=stdin, capture_output=True, timeout=timeout + 15)
    except subprocess.TimeoutExpired as e:
        raise HttpError("timeout") from e
    out = p.stdout
    if _META not in out:
        raise HttpError(p.stderr.decode("utf-8", "ignore")[:200] or f"curl exit {p.returncode}")
    body, meta = out.rsplit(_META, 1)
    status, _, ctype = meta.decode("utf-8", "ignore").partition("|")
    try:
        status = int(status)
    except ValueError:
        status = 0
    if status == 0:
        raise HttpError(p.stderr.decode("utf-8", "ignore")[:200] or "no response")
    if max_bytes:
        body = body[:max_bytes]
    return Resp(status, ctype, body)


def get(url, timeout=10, max_bytes=None, params=None):
    if shutil.which("curl"):
        args = []
        if params:
            for k, v in params.items():
                args += ["--data-urlencode", f"{k}={v}"]
            args = ["-G"] + args
        return _curl(args + [url], timeout, max_bytes=max_bytes)
    import requests
    try:
        r = requests.get(url, params=params, timeout=timeout, headers={"User-Agent": USER_AGENT})
    except requests.RequestException as e:
        raise HttpError(str(e)) from e
    return Resp(r.status_code, r.headers.get("content-type", ""), r.content[:max_bytes] if max_bytes else r.content)


def post_form(url, data, timeout=240):
    if shutil.which("curl"):
        args = []
        for k in data:
            args += ["--data-urlencode", f"{k}@-"]
        # only one field is sent from stdin here (the Overpass query)
        key = next(iter(data))
        return _curl(["--data-urlencode", f"{key}@-", url], timeout, stdin=data[key].encode("utf-8"))
    import requests
    try:
        r = requests.post(url, data=data, timeout=timeout, headers={"User-Agent": USER_AGENT})
    except requests.RequestException as e:
        raise HttpError(str(e)) from e
    return Resp(r.status_code, r.headers.get("content-type", ""), r.content)
