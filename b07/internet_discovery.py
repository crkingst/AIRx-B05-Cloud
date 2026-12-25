"""AIRx internet discovery for Kodi repositories and public media feeds.

Searches GitLab and Codeberg in addition to GitHub, scans independent Kodi
repository indexes, and imports user-selected M3U/PLS/XSPF/RSS feeds.
All repository installs are revalidated from the downloaded archive.
"""
import gzip
import hashlib
import io
import json
import os
import re
import stat
import zipfile
from html.parser import HTMLParser
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urljoin, urlsplit
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET

USER_AGENT = "AIRx-Universal-Entertainment-Hub/0.7.2"
MAX_JSON = 3 * 1024 * 1024
MAX_INDEX = 18 * 1024 * 1024
MAX_ARCHIVE = 60 * 1024 * 1024
MAX_FILES = 5000
MAX_UNPACKED = 180 * 1024 * 1024
MAX_PLAYLIST_ROWS = 10000


class DiscoveryError(Exception):
    pass


def validate_url(url, allow_http=False):
    if not isinstance(url, str) or len(url) > 2048:
        raise DiscoveryError("Enter a valid web address.")
    parsed = urlsplit(url.strip())
    schemes = ("https", "http") if allow_http else ("https",)
    if parsed.scheme.lower() not in schemes or not parsed.hostname:
        raise DiscoveryError("Use a valid " + ("HTTP or HTTPS" if allow_http else "HTTPS") + " address.")
    if parsed.username or parsed.password or any(ord(c) < 32 for c in url):
        raise DiscoveryError("Credentials and control characters are not allowed in source URLs.")
    if parsed.port and not 1 <= parsed.port <= 65535:
        raise DiscoveryError("Invalid network port.")
    host = parsed.hostname.lower().rstrip(".")
    if host in ("localhost", "localhost.localdomain") or host.endswith(".local"):
        raise DiscoveryError("Internet discovery cannot scan local hostnames. Use Kodi's local network source picker for LAN media.")
    return parsed


def read_url(url, limit=MAX_INDEX, headers=None, allow_http=False):
    validate_url(url, allow_http=allow_http)
    request_headers = {"User-Agent": USER_AGENT, "Accept": "*/*"}
    request_headers.update(headers or {})
    request = Request(url, headers=request_headers)
    try:
        with urlopen(request, timeout=22) as response:
            final_url = response.geturl()
            final = validate_url(final_url, allow_http=allow_http)
            if not allow_http and final.scheme.lower() != "https":
                raise DiscoveryError("The server redirected away from HTTPS.")
            length = response.headers.get("Content-Length")
            if length and int(length) > limit:
                raise DiscoveryError("The remote file exceeds AIRx's download limit.")
            chunks = []
            total = 0
            while True:
                chunk = response.read(65536)
                if not chunk:
                    break
                total += len(chunk)
                if total > limit:
                    raise DiscoveryError("The remote file exceeds AIRx's download limit.")
                chunks.append(chunk)
            return b"".join(chunks), final_url, response.headers.get("Content-Type", "")
    except HTTPError as exc:
        raise DiscoveryError("Website returned HTTP " + str(exc.code) + ".") from exc
    except URLError as exc:
        raise DiscoveryError("Could not reach that website. Check the Fire TV internet connection.") from exc
    except OSError as exc:
        raise DiscoveryError("Network request failed: " + str(exc)[:140]) from exc


def json_url(url):
    raw, _, _ = read_url(url, MAX_JSON, {"Accept": "application/json"})
    try:
        return json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise DiscoveryError("The source returned invalid JSON.") from exc


def _repo_manifest(raw, path):
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        return None
    addon_id = root.attrib.get("id", "")
    if not re.fullmatch(r"repository\.[A-Za-z0-9._-]+", addon_id):
        return None
    if root.find("extension[@point='xbmc.addon.repository']") is None:
        return None
    parent = path.rsplit("/", 1)[0] if "/" in path else ""
    if parent and parent.split("/")[-1] != addon_id:
        return None
    version = root.attrib.get("version", "unknown")
    if not re.fullmatch(r"[A-Za-z0-9._+-]{1,40}", version):
        return None
    return {
        "addon_id": addon_id,
        "name": str(root.attrib.get("name") or addon_id)[:120],
        "version": version,
        "addon_path": parent,
        "manifest_path": path,
    }


def _archive_manifest(payload):
    try:
        archive = zipfile.ZipFile(io.BytesIO(payload), "r")
    except (OSError, zipfile.BadZipFile) as exc:
        raise DiscoveryError("The project archive is not a valid ZIP file.") from exc
    with archive:
        members = archive.infolist()
        if len(members) > MAX_FILES * 5:
            raise DiscoveryError("The project archive contains too many files.")
        total = 0
        candidates = []
        for member in members:
            name = member.filename.replace("\\", "/")
            if name.startswith("/") or any(part in ("", ".", "..") for part in name.split("/")):
                if name.endswith("/"):
                    continue
                raise DiscoveryError("The project archive contains an unsafe path.")
            mode = (member.external_attr >> 16) & 0xFFFF
            if stat.S_ISLNK(mode):
                raise DiscoveryError("The project archive contains a symbolic link.")
            total += int(member.file_size or 0)
            if total > MAX_UNPACKED:
                raise DiscoveryError("The project archive expands beyond AIRx's safety limit.")
            if not member.is_dir() and name.rsplit("/", 1)[-1] == "addon.xml":
                candidates.append(member)
        for member in candidates[:100]:
            if member.file_size > 512 * 1024:
                continue
            info = _repo_manifest(archive.read(member), member.filename)
            if info:
                info["archive_prefix"] = member.filename[:-len("addon.xml")]
                return info
    raise DiscoveryError("No correctly structured Kodi repository add-on was found in this project.")


def _project_archive(provider, item):
    branch = str(item.get("default_branch") or "main")
    if not re.fullmatch(r"[A-Za-z0-9._/-]{1,200}", branch) or ".." in branch.split("/"):
        raise DiscoveryError("The project has an invalid default branch.")
    if provider == "GitLab":
        project_id = item.get("id")
        if not isinstance(project_id, int):
            raise DiscoveryError("GitLab did not return a project ID.")
        url = "https://gitlab.com/api/v4/projects/" + str(project_id) + "/repository/archive.zip?" + urlencode({"sha": branch})
    elif provider == "Codeberg":
        full_name = str(item.get("full_name") or "")
        if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", full_name):
            raise DiscoveryError("Codeberg returned an invalid project name.")
        url = "https://codeberg.org/api/v1/repos/" + full_name + "/archive/" + quote(branch, safe="") + ".zip"
    else:
        raise DiscoveryError("Unsupported project host.")
    payload, _, _ = read_url(url, MAX_ARCHIVE, {"Accept": "application/zip"})
    info = _archive_manifest(payload)
    info.update({
        "provider": provider,
        "full_name": item.get("full_name", ""),
        "branch": branch,
        "project_url": item.get("web_url", ""),
        "stars": int(item.get("stars") or 0),
        "archive_url": url,
    })
    return info


def search_gitlab(query, limit=8):
    params = urlencode({
        "search": str(query or "Kodi repository")[:100],
        "visibility": "public",
        "simple": "true",
        "per_page": max(1, min(int(limit), 15)),
        "order_by": "last_activity_at",
        "sort": "desc",
    })
    data = json_url("https://gitlab.com/api/v4/projects?" + params)
    if not isinstance(data, list):
        raise DiscoveryError("GitLab returned an unexpected project list.")
    results = []
    for item in data:
        if not isinstance(item, dict) or item.get("archived") or item.get("empty_repo"):
            continue
        full_name = str(item.get("path_with_namespace") or "")
        if not full_name:
            continue
        results.append({
            "provider": "GitLab",
            "id": item.get("id"),
            "full_name": full_name,
            "name": str(item.get("name") or full_name)[:120],
            "description": str(item.get("description") or "")[:180],
            "default_branch": str(item.get("default_branch") or "main"),
            "stars": int(item.get("star_count") or 0),
            "web_url": str(item.get("web_url") or ""),
        })
    return results


def search_codeberg(query, limit=8):
    params = urlencode({
        "q": str(query or "Kodi repository")[:100],
        "limit": max(1, min(int(limit), 15)),
        "sort": "updated",
        "order": "desc",
    })
    data = json_url("https://codeberg.org/api/v1/repos/search?" + params)
    items = data.get("data", []) if isinstance(data, dict) else []
    if not isinstance(items, list):
        raise DiscoveryError("Codeberg returned an unexpected project list.")
    results = []
    for item in items:
        if not isinstance(item, dict) or item.get("archived") or item.get("empty"):
            continue
        full_name = str(item.get("full_name") or "")
        if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", full_name):
            continue
        results.append({
            "provider": "Codeberg",
            "full_name": full_name,
            "name": str(item.get("name") or full_name)[:120],
            "description": str(item.get("description") or "")[:180],
            "default_branch": str(item.get("default_branch") or "main"),
            "stars": int(item.get("stars_count") or 0),
            "web_url": str(item.get("html_url") or ""),
        })
    return results


def search_external_repositories(query="Kodi repository", limit_per_host=6):
    """Search GitLab and Codeberg, then inspect archives before returning results."""
    results = []
    errors = []
    for provider, search_fn in (("GitLab", search_gitlab), ("Codeberg", search_codeberg)):
        try:
            candidates = search_fn(query, limit_per_host)
        except DiscoveryError as exc:
            errors.append(provider + ": " + str(exc))
            continue
        inspected = 0
        for item in candidates:
            if inspected >= 5 or len(results) >= 10:
                break
            inspected += 1
            try:
                results.append(_project_archive(provider, item))
            except DiscoveryError:
                continue
    return results, errors


def package_external_repository(info, download_dir):
    url = info.get("archive_url")
    if not isinstance(url, str):
        raise DiscoveryError("The verified project archive URL is missing; scan the source again.")
    payload, _, _ = read_url(url, MAX_ARCHIVE, {"Accept": "application/zip"})
    verified = _archive_manifest(payload)
    if verified.get("addon_id") != info.get("addon_id") or verified.get("version") != info.get("version"):
        raise DiscoveryError("The repository changed after discovery. Scan it again before installing.")
    prefix = verified.get("archive_prefix", "")
    addon_id = verified.get("addon_id", "")
    if not prefix or not addon_id.startswith("repository."):
        raise DiscoveryError("The repository package has not passed AIRx verification.")
    os.makedirs(download_dir, exist_ok=True)
    output = os.path.join(download_dir, addon_id + "-" + str(info.get("version", "unknown")) + ".zip")
    temp = output + ".tmp"
    count = 0
    expanded = 0
    try:
        with zipfile.ZipFile(io.BytesIO(payload), "r") as source:
            with zipfile.ZipFile(temp, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as target:
                for member in source.infolist():
                    name = member.filename.replace("\\", "/")
                    if not name.startswith(prefix):
                        continue
                    relative = name[len(prefix):]
                    if not relative or member.is_dir():
                        continue
                    if relative.startswith("/") or any(part in ("", ".", "..") for part in relative.split("/")):
                        raise DiscoveryError("The repository archive contains an unsafe path.")
                    mode = (member.external_attr >> 16) & 0xFFFF
                    if stat.S_ISLNK(mode):
                        raise DiscoveryError("The repository archive contains a symbolic link.")
                    count += 1
                    expanded += int(member.file_size or 0)
                    if count > MAX_FILES or expanded > MAX_UNPACKED:
                        raise DiscoveryError("The repository add-on exceeds AIRx package limits.")
                    target.writestr(addon_id + "/" + relative, source.read(member))
        with zipfile.ZipFile(temp, "r") as check:
            if check.testzip() is not None or addon_id + "/addon.xml" not in check.namelist():
                raise DiscoveryError("The generated Kodi repository ZIP failed verification.")
            root = ET.fromstring(check.read(addon_id + "/addon.xml"))
            if root.attrib.get("id") != addon_id or root.find("extension[@point='xbmc.addon.repository']") is None:
                raise DiscoveryError("The generated ZIP is not the repository we inspected.")
        os.replace(temp, output)
        return output
    except Exception:
        try:
            if os.path.exists(temp):
                os.remove(temp)
        except OSError:
            pass
        raise


class _Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
    def handle_starttag(self, tag, attrs):
        if tag.lower() == "a":
            href = dict(attrs).get("href")
            if href:
                self.links.append(href)


def scan_website(url):
    """Inspect a direct ZIP, Kodi addons.xml index, or HTML directory for repo ZIPs."""
    parsed = validate_url(url)
    path = urlsplit(url).path.lower()
    raw, final_url, content_type = read_url(url, MAX_ARCHIVE if path.endswith(".zip") else MAX_INDEX)
    if path.endswith(".zip") or raw[:4] == b"PK\x03\x04":
        info = _archive_manifest(raw)
        info.update({"provider": "Website", "zip_url": final_url, "project_url": final_url})
        return [info]
    if path.endswith(".gz") or raw[:2] == b"\x1f\x8b":
        try:
            with gzip.GzipFile(fileobj=io.BytesIO(raw)) as compressed:
                raw = compressed.read(MAX_INDEX + 1)
        except OSError as exc:
            raise DiscoveryError("The compressed repository index could not be read.") from exc
        if len(raw) > MAX_INDEX:
            raise DiscoveryError("The decompressed repository index exceeds AIRx's limit.")
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        parser = _Links()
        try:
            parser.feed(raw.decode("utf-8", "replace"))
        except Exception:
            parser.links = []
        candidates = []
        for href in parser.links[:150]:
            absolute = urljoin(final_url, href)
            if urlsplit(absolute).path.lower().endswith(".zip"):
                try:
                    data, resolved, _ = read_url(absolute, MAX_ARCHIVE)
                    info = _archive_manifest(data)
                    info.update({"provider": "Website", "zip_url": resolved, "project_url": final_url})
                    candidates.append(info)
                except DiscoveryError:
                    continue
                if len(candidates) >= 10:
                    break
        if candidates:
            return candidates
        raise DiscoveryError("No Kodi addons.xml index or compatible repository ZIP links were found on that page.")
    nodes = root.findall(".//addon")
    candidates = []
    base = urljoin(final_url, "./")
    for node in nodes[:1000]:
        addon_id = node.attrib.get("id", "")
        version = node.attrib.get("version", "")
        if not addon_id.startswith("repository.") or not re.fullmatch(r"[A-Za-z0-9._+-]{1,40}", version):
            continue
        zip_url = urljoin(base, addon_id + "/" + addon_id + "-" + version + ".zip")
        try:
            data, resolved, _ = read_url(zip_url, MAX_ARCHIVE)
            info = _archive_manifest(data)
            if info["addon_id"] != addon_id:
                continue
            info.update({"provider": "Website", "zip_url": resolved, "project_url": final_url})
            candidates.append(info)
        except DiscoveryError:
            continue
        if len(candidates) >= 10:
            break
    if not candidates:
        raise DiscoveryError("The index did not expose a downloadable repository ZIP that AIRx could verify. Paste the exact repository ZIP URL instead.")
    return candidates


def feed_id(url):
    return "airx.feed." + hashlib.sha256(url.encode("utf-8")).hexdigest()[:12]


def _m3u_rows(text):
    rows = []
    title = ""
    attrs = {}
    for raw in text.splitlines()[:MAX_PLAYLIST_ROWS * 3]:
        line = raw.strip().lstrip("\ufeff")
        if not line:
            continue
        if line.upper().startswith("#EXTINF:"):
            parts = re.split(r""",(?=(?:[^\x22]*\x22[^\x22]*\x22)*[^\x22]*$)""", line, maxsplit=1)
            meta, sep, label = parts[0], len(parts) > 1, parts[1] if len(parts) > 1 else ""
            title = label.strip() if sep else ""
            attrs = {key.casefold(): value.strip() for key, value in
                     re.findall(r"""([\w-]+)\s*=\s*["']([^"']*)["']""", meta)}
        elif line.upper().startswith("#EXTGRP:"):
            attrs["group-title"] = line.split(":", 1)[1].strip()
        elif line.startswith("#"):
            continue
        elif line.lower().startswith(("https://", "http://")):
            parsed = urlsplit(line)
            if parsed.username or parsed.password or not parsed.hostname:
                title, attrs = "", {}
                continue
            group = attrs.get("group-title", "")
            stream_type = (attrs.get("tvg-type") or attrs.get("type") or "").casefold()
            group_low = group.casefold()
            is_audio = stream_type in ("audio", "radio", "podcast") or any(
                token in group_low for token in ("radio", "podcast", "audio", "talk radio"))
            is_movie = stream_type in ("movie", "movies", "vod") or any(
                token in group_low for token in ("movie", "movies", "film", "cinema", "vod movies"))
            is_series = stream_type in ("series", "tvshow", "episode", "tv series") or any(
                token in group_low for token in ("tv series", "series", "episodes", "tv shows"))
            explicit_live = stream_type in ("live", "live_tv", "channel") or (bool(attrs.get("tvg-id")) and not stream_type in ("movie", "movies", "vod", "series", "tvshow", "episode", "tv series") and not any(t in group_low for t in ("vod", "tv series", "episodes")))
            if not explicit_live and not is_movie and not is_series and re.search(r"(?i)\bS\d{1,2}E\d{1,3}\b", title):
                is_series = True
            if explicit_live:
                is_movie = is_series = False
            if is_series:
                is_movie = False
            if not is_audio:
                name = title or attrs.get("tvg-name") or parsed.path.rsplit("/", 1)[-1] or parsed.hostname
                section = "Movies" if is_movie else ("TV Series" if is_series else "Live TV")
                media_type = "movie" if is_movie else ("tvshow" if is_series else "live_tv")
                media_class = "video" if (is_movie or is_series) else "live_tv"
                rows.append({
                    "filetype": "file", "file": line, "title": name[:180],
                    "label": name[:180], "genre": group[:100], "section": section,
                    "year": int(re.search(r"\((19\d{2}|20\d{2})\)\s*$", name).group(1)) if is_movie and re.search(r"\((19\d{2}|20\d{2})\)\s*$", name) else 0,
                    "type": media_type, "media_class": media_class, "is_live": not (is_movie or is_series),
                    "tvg_id": attrs.get("tvg-id", "")[:180],
                    "tvg_name": attrs.get("tvg-name", "")[:180],
                    "country": attrs.get("tvg-country", attrs.get("country", ""))[:80],
                    "thumbnail": attrs.get("tvg-logo", "")[:1024],
                    "network": attrs.get("tvg-network", attrs.get("network", ""))[:120],
                    "city": attrs.get("tvg-city", attrs.get("city", ""))[:120],
                    "market": attrs.get("tvg-market", attrs.get("market", ""))[:120],
                    "region": attrs.get("tvg-region", attrs.get("region", ""))[:120],
                    "zip": attrs.get("tvg-zip", attrs.get("zip", ""))[:20],
                    "latitude": attrs.get("tvg-lat", attrs.get("latitude", ""))[:30],
                    "longitude": attrs.get("tvg-lon", attrs.get("longitude", ""))[:30],
                })
            title, attrs = "", {}
            if len(rows) >= MAX_PLAYLIST_ROWS:
                break
    return rows


def _pls_rows(text):
    fields = {}
    for line in text.splitlines()[:MAX_PLAYLIST_ROWS * 4]:
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        fields[key.strip()] = value.strip()
    rows = []
    for key, url in fields.items():
        match = re.fullmatch(r"File([0-9]+)", key, re.I)
        if not match or not url.lower().startswith(("https://", "http://")):
            continue
        title = fields.get("Title" + match.group(1), urlsplit(url).hostname or "Radio")
        rows.append({"filetype": "file", "file": url, "title": title[:180],
                     "label": title[:180], "genre": "Radio", "section": "Radio",
                     "type": "audio"})
        if len(rows) >= MAX_PLAYLIST_ROWS:
            break
    return rows


def _xspf_rows(raw):
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise DiscoveryError("The XSPF playlist is not valid XML.") from exc
    rows = []
    for track in root.findall(".//{*}track")[:MAX_PLAYLIST_ROWS]:
        title = track.findtext("{*}title") or "Untitled stream"
        location = track.findtext("{*}location") or ""
        if location.lower().startswith(("https://", "http://")):
            rows.append({"filetype": "file", "file": location, "title": title[:180],
                         "label": title[:180], "genre": "Radio", "section": "Radio",
                         "type": "audio"})
    return rows


def _rss_rows(raw):
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise DiscoveryError("The RSS or Atom feed is not valid XML.") from exc
    rows = []
    for item in root.findall(".//item") + root.findall(".//{*}entry"):
        title = item.findtext("title") or item.findtext("{*}title") or "Podcast episode"
        enclosure = item.find("enclosure")
        if enclosure is None:
            enclosure = item.find("{*}enclosure")
        url = enclosure.attrib.get("url", "") if enclosure is not None else ""
        if not url:
            for link in item.findall("link") + item.findall("{*}link"):
                if link.attrib.get("rel") == "enclosure":
                    url = link.attrib.get("href", "")
                    break
        if url.lower().startswith(("https://", "http://")):
            rows.append({"filetype": "file", "file": url, "title": title[:180],
                         "label": title[:180], "genre": "Podcast", "section": "Radio & Podcasts",
                         "type": "audio"})
        if len(rows) >= MAX_PLAYLIST_ROWS:
            break
    return rows


def parse_media_feed(raw, url, content_type=""):
    if not isinstance(raw, bytes):
        raw = str(raw).encode("utf-8")
    if raw[:2] == b"\x1f\x8b":
        try:
            with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
                raw = stream.read(MAX_INDEX + 1)
            if len(raw) > MAX_INDEX:
                raise DiscoveryError("The decompressed playlist exceeds AIRx limits.")
        except OSError as exc:
            raise DiscoveryError("The compressed playlist could not be read.") from exc
    text = raw.decode("utf-8-sig", "replace")
    path = urlsplit(url).path.lower()
    if "#EXT-X-" in text and text.lstrip().upper().startswith("#EXTM3U"):
        rows = [{
            "filetype": "file", "file": url, "title": urlsplit(url).hostname or "Live stream",
            "section": "Live TV", "type": "live_tv", "media_class": "live_tv", "is_live": True,
        }]
    elif text.lstrip().upper().startswith("#EXTM3U") or path.endswith((".m3u", ".m3u8")):
        rows = _m3u_rows(text)
    else:
        raise DiscoveryError("AIRx accepts M3U/M3U8 video playlists. Radio and podcasts belong in RADIOx.")
    if not rows:
        raise DiscoveryError("No video entries were found. Audio and podcast feeds belong in RADIOx.")
    return rows


def playlist_epg_urls(raw, playlist_url):
    """Read M3U XMLTV URLs, preferring US national, local and sports feeds."""
    if not isinstance(raw, bytes):
        raw = str(raw).encode("utf-8")
    if raw[:2] == b"\x1f\x8b":
        try:
            with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
                raw = stream.read(MAX_INDEX + 1)
        except OSError:
            return []
    urls = []
    text = raw.decode("utf-8-sig", "replace")
    for line in text.splitlines()[:20]:
        if not line.lstrip().upper().startswith("#EXTM3U"):
            continue
        attrs = re.findall(r"""(?:url-tvg|x-tvg-url|tvg-url)\s*=\s*["']([^"']+)["']""", line, re.I)
        for value in attrs:
            for candidate in re.split(r"[,;]", value):
                if not candidate.strip():
                    continue
                candidate = urljoin(playlist_url, candidate.strip())
                try:
                    validate_url(candidate, allow_http=True)
                    if candidate not in urls:
                        urls.append(candidate)
                except (DiscoveryError, ValueError):
                    continue
    # Large international playlists can advertise dozens or hundreds of EPG files.
    # When US-specific feeds exist, use those first so US Favorites Guide refreshes
    # remain practical and include local and sports listings.
    us_feeds = [url for url in urls if re.search(
        r"/epg_ripper_US(?:\d*|_LOCALS\d*|_SPORTS\d*)\.xml(?:\.gz)?$",
        urlsplit(url).path, re.I)]
    if us_feeds:
        return us_feeds[:12]
    return urls[:20]

def playlist_epg_url(raw, playlist_url):
    urls = playlist_epg_urls(raw, playlist_url)
    return urls[0] if urls else ""


def load_media_feed_details(url):
    validate_url(url, allow_http=True)
    raw, final_url, content_type = read_url(url, MAX_INDEX, allow_http=True)
    rows = parse_media_feed(raw, final_url, content_type)
    return rows, final_url, "\n".join(playlist_epg_urls(raw, final_url))


def load_media_feed(url):
    rows, final_url, _ = load_media_feed_details(url)
    return rows, final_url


def search_radio_stations(query, limit=20):
    params = urlencode({"name": str(query or "")[:100], "limit": max(1, min(int(limit), 30)),
                        "hidebroken": "true", "order": "clickcount", "reverse": "true"})
    url = "https://de1.api.radio-browser.info/json/stations/search?" + params
    data = json_url(url)
    if not isinstance(data, list):
        raise DiscoveryError("Radio directory returned an unexpected response.")
    results = []
    for item in data:
        if not isinstance(item, dict):
            continue
        stream = str(item.get("url_resolved") or item.get("url") or "")
        if not stream.lower().startswith(("https://", "http://")):
            continue
        parsed = urlsplit(stream)
        if not parsed.hostname or parsed.username or parsed.password:
            continue
        results.append({
            "name": str(item.get("name") or "Radio station")[:140],
            "url": stream,
            "country": str(item.get("country") or "")[:60],
            "tags": str(item.get("tags") or "")[:120],
            "codec": str(item.get("codec") or "")[:20],
            "bitrate": int(item.get("bitrate") or 0),
        })
    return results
