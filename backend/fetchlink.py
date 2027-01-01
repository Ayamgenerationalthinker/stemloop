"""Fetch a song from a share link (Google Drive, Dropbox, OneDrive or a direct link to a file).

The server downloads it, so the phone sends nothing. Only public web addresses are
allowed: every hop of a redirect is checked so a link can't reach our own network.
"""
import ipaddress
import re
import socket
import urllib.error
import urllib.parse
import urllib.request

EXT_BY_TYPE = {"audio/mpeg": ".mp3", "audio/mp3": ".mp3", "audio/wav": ".wav", "audio/x-wav": ".wav", "audio/wave": ".wav",
               "audio/flac": ".flac", "audio/x-flac": ".flac", "audio/ogg": ".ogg", "audio/opus": ".opus",
               "audio/mp4": ".m4a", "audio/x-m4a": ".m4a", "audio/aac": ".aac", "video/mp4": ".m4a"}


class LinkError(Exception):
    pass


def normalize(url: str) -> str:
    """Turn a share page link into a direct download link."""
    url = url.strip()
    if not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    u = urllib.parse.urlparse(url)
    host = (u.hostname or "").lower()
    if host.endswith("drive.google.com"):
        m = re.search(r"/file/d/([\w-]+)", u.path) or re.search(r"[?&]id=([\w-]+)", url)
        if not m:
            raise LinkError("That Google Drive link isn't a single file. Open the song in Drive, tap Share, and copy the link.")
        return f"https://drive.usercontent.google.com/download?id={m.group(1)}&export=download&confirm=t"
    if host.endswith("dropbox.com"):
        q = urllib.parse.parse_qs(u.query)
        q["dl"] = ["1"]
        return urllib.parse.urlunparse(u._replace(query=urllib.parse.urlencode(q, doseq=True)))
    if host in ("1drv.ms", "onedrive.live.com"):
        return url + ("&" if "?" in url else "?") + "download=1"
    return url


def _check_host(url: str):
    u = urllib.parse.urlparse(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise LinkError("Use a link that starts with https://")
    try:
        infos = socket.getaddrinfo(u.hostname, u.port or (443 if u.scheme == "https" else 80), proto=socket.IPPROTO_TCP)
    except socket.gaierror:
        raise LinkError("That link's website can't be found. Check the link and try again.")
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if not ip.is_global:
            raise LinkError("That link can't be used.")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def _filename(resp, url):
    cd = resp.headers.get("content-disposition") or ""
    m = re.search(r"filename\*=UTF-8''([^;]+)", cd, re.I) or re.search(r'filename="?([^";]+)"?', cd, re.I)
    name = urllib.parse.unquote(m.group(1)) if m else urllib.parse.unquote(urllib.parse.urlparse(url).path.rsplit("/", 1)[-1])
    return name.strip() or "song"


def fetch(url: str, dest_base, allowed: set, max_bytes: int, timeout=25, opener=None):
    """Download to dest_base + extension. Returns (path, filename)."""
    url = normalize(url)
    opener = opener or urllib.request.build_opener(_NoRedirect)
    for _ in range(6):
        _check_host(url)
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Tunewell song fetch)", "Accept": "*/*"})
        try:
            resp = opener.open(req, timeout=timeout)
        except urllib.error.HTTPError as e:
            if e.code in (301, 302, 303, 307, 308) and e.headers.get("location"):
                url = urllib.parse.urljoin(url, e.headers["location"])
                continue
            if e.code in (401, 403):
                raise LinkError("That file is private. Set sharing to \"Anyone with the link\" and try again.")
            if e.code == 404:
                raise LinkError("Nothing was found at that link.")
            raise LinkError("That link didn't work. Check it and try again.")
        except (urllib.error.URLError, TimeoutError, OSError):
            raise LinkError("That link didn't respond. Check it and try again.")
        break
    else:
        raise LinkError("That link redirects too many times.")

    with resp:
        ctype = (resp.headers.get("content-type") or "").split(";")[0].strip().lower()
        if ctype.startswith("text/html"):
            raise LinkError("That link opens a web page, not a song file. Use a share link to the file itself, "
                            "set to \"Anyone with the link\".")
        name = _filename(resp, url)[:200]
        ext = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
        if ext not in allowed:
            ext = EXT_BY_TYPE.get(ctype, "")
            if not ext:
                raise LinkError(f"That link isn't a song file. Use one of: {', '.join(sorted(allowed))}")
            name = (name.rsplit(".", 1)[0] if "." in name else name) + ext
        n = int(resp.headers.get("content-length") or 0)
        if n > max_bytes:
            raise LinkError(f"Songs must be {max_bytes // (1024 * 1024)} MB or smaller.")
        path = f"{dest_base}{ext}"
        size = 0
        with open(path, "wb") as f:
            while chunk := resp.read(1024 * 256):
                size += len(chunk)
                if size > max_bytes:
                    raise LinkError(f"Songs must be {max_bytes // (1024 * 1024)} MB or smaller.")
                f.write(chunk)
        if size == 0:
            raise LinkError("That file is empty.")
    return path, name
