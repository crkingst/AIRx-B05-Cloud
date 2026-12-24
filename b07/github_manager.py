"""Safe GitHub discovery and Kodi repository ZIP packaging for AIRx.
GitHub discovery is public and read-only. Installation is always user-confirmed.
"""
import json
import os
import re
import stat
import zipfile
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, quote
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET

API = "https://api.github.com"
MAX_API = 8 * 1024 * 1024
MAX_ARCHIVE = 60 * 1024 * 1024
MAX_UNPACKED = 180 * 1024 * 1024
MAX_FILES = 2500
ADDON_ID_RE = re.compile(r"^(?:repository|plugin\.video)\.[A-Za-z0-9._-]+$")

class GitHubError(Exception):
    pass

def _read_url(url, limit, headers=None):
    request_headers = {"User-Agent": "AIRx-Universal-Entertainment-Hub/0.7",
                       "Accept": "application/vnd.github+json"}
    if headers:
        request_headers.update(headers)
    request = Request(url, headers=request_headers)
    try:
        with urlopen(request, timeout=30) as response:
            final_scheme = response.geturl().split(":", 1)[0].lower()
            if final_scheme != "https":
                raise GitHubError("GitHub redirected away from HTTPS.")
            length = response.headers.get("Content-Length")
            if length and int(length) > limit:
                raise GitHubError("GitHub response is larger than the AIRx safety limit.")
            data = response.read(limit + 1)
            if len(data) > limit:
                raise GitHubError("GitHub response is larger than the AIRx safety limit.")
            return data
    except HTTPError as exc:
        if exc.code == 403:
            raise GitHubError("GitHub search/API rate limit reached. Wait a minute and try again.") from exc
        if exc.code == 404:
            raise GitHubError("GitHub repository or file was not found.") from exc
        raise GitHubError("GitHub returned HTTP " + str(exc.code) + ".") from exc
    except URLError as exc:
        raise GitHubError("Could not reach GitHub. Check the Fire TV internet connection.") from exc
    except OSError as exc:
        raise GitHubError("Network error while contacting GitHub: " + str(exc)[:160]) from exc

def _api(path):
    raw = _read_url(API + path, MAX_API)
    try:
        return json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise GitHubError("GitHub returned an unreadable response.") from exc

def parse_repository_url(value):
    """Return owner/name for an ordinary public GitHub repository URL."""
    from urllib.parse import urlsplit
    parsed = urlsplit((value or "").strip())
    if parsed.scheme != "https" or parsed.hostname not in ("github.com", "www.github.com"):
        return None
    parts = [p for p in parsed.path.split("/") if p]
    if len(parts) < 2:
        return None
    owner, name = parts[0], parts[1]
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", owner) or not re.fullmatch(r"[A-Za-z0-9_.-]+", name):
        return None
    if name.endswith(".git"):
        name = name[:-4]
    return owner + "/" + name

def search_repositories(query, limit=15):
    query = " ".join(str(query or "").split()).strip()
    if not query:
        raise GitHubError("Enter a name or topic to search.")
    if not re.search(r"\b(kodi|xbmc)\b", query, re.I):
        query += " kodi"
    params = urlencode({"q": query + " in:name,description,readme",
                        "sort": "updated", "order": "desc",
                        "per_page": max(1, min(int(limit), 20))})
    result = _api("/search/repositories?" + params)
    items = result.get("items", [])
    found = []
    for item in items:
        if not isinstance(item, dict) or item.get("archived") or item.get("disabled"):
            continue
        full_name = item.get("full_name", "")
        if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", full_name):
            continue
        found.append({
            "full_name": full_name,
            "description": str(item.get("description") or "")[:240],
            "default_branch": str(item.get("default_branch") or "main"),
            "stars": int(item.get("stargazers_count") or 0),
            "updated_at": str(item.get("updated_at") or ""),
            "html_url": str(item.get("html_url") or ""),
            "archived": False,
        })
    return found

def _manifest(raw, path):
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        return None
    addon_id = root.attrib.get("id", "")
    if not ADDON_ID_RE.fullmatch(addon_id):
        return None
    repository = root.find("extension[@point='xbmc.addon.repository']") is not None
    plugin = root.find("extension[@point='xbmc.python.pluginsource']")
    video = plugin is not None and "video" in (plugin.findtext("provides") or "").split()
    if not (repository or video) or (repository != addon_id.startswith("repository.")):
        return None
    parent = path.rsplit("/", 1)[0] if "/" in path else ""
    if parent and parent.split("/")[-1] != addon_id:
        return None
    version = root.attrib.get("version", "unknown")
    if not re.fullmatch(r"[A-Za-z0-9._+-]{1,40}", version):
        return None
    return {"addon_id": addon_id,
            "version": version,
            "name": str(root.attrib.get("name") or addon_id)[:120],
            "description": (root.findtext("extension/description") or root.findtext("extension/summary") or "")[:240],
            "addon_path": parent,
            "manifest_path": path,
            "repository": repository,
            "kind": "repository" if repository else "video_addon"}

def inspect_repository(full_name, preferred_addon_id=None):
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", str(full_name or "")):
        raise GitHubError("Invalid GitHub repository name.")
    meta = _api("/repos/" + full_name)
    if meta.get("archived") or meta.get("disabled") or meta.get("private"):
        raise GitHubError("This repository is archived, disabled or private.")
    branch = str(meta.get("default_branch") or "")
    if not branch or len(branch) > 200:
        raise GitHubError("GitHub did not provide a usable default branch.")
    tree = _api("/repos/" + full_name + "/git/trees/" + quote(branch, safe="/") + "?recursive=1")
    if tree.get("truncated"):
        raise GitHubError("This GitHub project is too large to verify safely. Use its official repository ZIP URL instead.")
    candidates = []
    for entry in tree.get("tree", []):
        path = entry.get("path", "") if isinstance(entry, dict) else ""
        if path.rsplit("/", 1)[-1] != "addon.xml":
            continue
        parent = path.rsplit("/", 1)[0] if "/" in path else ""
        folder = parent.split("/")[-1] if parent else ""
        if not parent or folder.startswith(("repository.", "plugin.video.")):
            candidates.append(path)
    candidates.sort(key=lambda p: (0 if p.rsplit("/", 1)[-1] == "addon.xml" and not "/" in p else 1, p))
    for path in candidates[:30]:
        raw_url = "https://raw.githubusercontent.com/" + full_name + "/" + quote(branch, safe="/") + "/" + quote(path, safe="/")
        try:
            raw = _read_url(raw_url, 512 * 1024, {"Accept": "application/vnd.github.raw"})
        except GitHubError:
            continue
        info = _manifest(raw, path)
        if info and preferred_addon_id and info.get("addon_id") != preferred_addon_id:
            continue
        if info:
            info.update({"full_name": full_name, "branch": branch,
                         "stars": int(meta.get("stargazers_count") or 0),
                         "html_url": meta.get("html_url", ""),
                         "archived": False})
            return info
    raise GitHubError("This project does not contain a directly installable Kodi repository or video add-on. It may be source code only.")

def package_repository(info, download_dir):
    full_name = info["full_name"]
    branch = info["branch"]
    addon_id = info["addon_id"]
    os.makedirs(download_dir, exist_ok=True)
    source_path = os.path.join(download_dir, "github-source.zip")
    output_path = os.path.join(download_dir, addon_id + "-" + info["version"] + ".zip")
    url = "https://codeload.github.com/" + full_name + "/zip/refs/heads/" + quote(branch, safe="/")
    request = Request(url, headers={"User-Agent": "AIRx-Universal-Entertainment-Hub/0.7"})
    try:
        with urlopen(request, timeout=45) as response:
            if response.geturl().split(":", 1)[0].lower() != "https":
                raise GitHubError("GitHub archive redirected away from HTTPS.")
            length = response.headers.get("Content-Length")
            if length and int(length) > MAX_ARCHIVE:
                raise GitHubError("GitHub source archive exceeds 60 MB.")
            total = 0
            with open(source_path + ".tmp", "wb") as out:
                while True:
                    chunk = response.read(65536)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > MAX_ARCHIVE:
                        raise GitHubError("GitHub source archive exceeds 60 MB.")
                    out.write(chunk)
        os.replace(source_path + ".tmp", source_path)
    except HTTPError as exc:
        raise GitHubError("Could not download the GitHub source archive (HTTP " + str(exc.code) + ").") from exc
    except URLError as exc:
        raise GitHubError("Could not download the GitHub source archive. Check internet access.") from exc
    except OSError as exc:
        raise GitHubError("Download failed: " + str(exc)[:160]) from exc

    addon_path = info["addon_path"]
    suffix = (addon_path + "/" if addon_path else "") + "addon.xml"
    count = 0
    expanded = 0
    found_manifest = False
    try:
        with zipfile.ZipFile(source_path, "r") as source:
            members = source.infolist()
            if len(members) > MAX_FILES * 5:
                raise GitHubError("GitHub archive contains too many files.")
            prefix = None
            for member in members:
                name = member.filename.replace("\\", "/")
                if name.startswith("/") or any(part == ".." for part in name.split("/")):
                    raise GitHubError("GitHub archive contains an unsafe file path.")
                if name.endswith("/" + suffix):
                    prefix = name[:-len("addon.xml")]
                    break
            if prefix is None:
                raise GitHubError("Verified repository manifest was not present in the downloaded archive.")
            with zipfile.ZipFile(output_path + ".tmp", "w", zipfile.ZIP_DEFLATED, compresslevel=6) as packaged:
                for member in members:
                    name = member.filename.replace("\\", "/")
                    if not name.startswith(prefix):
                        continue
                    relative = name[len(prefix):]
                    if not relative or relative.endswith("/"):
                        continue
                    if relative.startswith("/") or any(part in ("", ".", "..") for part in relative.split("/")):
                        raise GitHubError("Repository archive contains an unsafe path.")
                    mode = (member.external_attr >> 16) & 0xFFFF
                    if stat.S_ISLNK(mode):
                        raise GitHubError("Repository archive contains a symbolic link.")
                    if member.is_dir():
                        continue
                    count += 1
                    expanded += int(member.file_size or 0)
                    if count > MAX_FILES or expanded > MAX_UNPACKED:
                        raise GitHubError("Repository add-on exceeds AIRx package safety limits.")
                    target = addon_id + "/" + relative
                    with source.open(member, "r") as src, packaged.open(target, "w") as dst:
                        while True:
                            chunk = src.read(65536)
                            if not chunk:
                                break
                            dst.write(chunk)
                    if relative == "addon.xml":
                        found_manifest = True
            if not found_manifest:
                raise GitHubError("Packaged repository is missing addon.xml.")
        with zipfile.ZipFile(output_path + ".tmp", "r") as check:
            if check.testzip() is not None:
                raise GitHubError("The generated repository ZIP failed its integrity check.")
            manifest = ET.fromstring(check.read(addon_id + "/addon.xml"))
            if manifest.attrib.get("id") != addon_id:
                raise GitHubError("Repository ID changed during packaging.")
        os.replace(output_path + ".tmp", output_path)
        return output_path
    except (OSError, zipfile.BadZipFile, KeyError, ET.ParseError, GitHubError) as exc:
        try:
            if os.path.exists(output_path + ".tmp"):
                os.remove(output_path + ".tmp")
        except OSError:
            pass
        raise GitHubError("Could not prepare a safe Kodi repository ZIP: " + str(exc)[:180]) from exc
    finally:
        try:
            if os.path.exists(source_path):
                os.remove(source_path)
            if os.path.exists(source_path + ".tmp"):
                os.remove(source_path + ".tmp")
        except OSError:
            pass
