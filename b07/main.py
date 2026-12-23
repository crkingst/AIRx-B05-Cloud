"""AIRx B07: GitHub repository discovery, real source management and unified media library."""
import json
import os
import re
import sys
import tempfile
import zipfile
from urllib.parse import urlencode, parse_qs, urlsplit
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET

import xbmc
import xbmcaddon
import xbmcgui
import xbmcplugin
import xbmcvfs

from smartlibrary import merge, search, group_id, source_allowed
from runtime_adapter import (ADDON_ID, MAX_PROVIDERS, addons, available_video_addons, providers,
                             repositories, media_sources, set_enabled,
                             index_provider)
from github_manager import (GitHubError, search_repositories,
                            inspect_repository, package_repository,
                            parse_repository_url)
from internet_discovery import (DiscoveryError, search_external_repositories,
                                package_external_repository, scan_website as inspect_website,
                                feed_id, load_media_feed, search_radio_stations)

BASE = sys.argv[0]
HANDLE = int(sys.argv[1])
ARGS = parse_qs(sys.argv[2].lstrip("?"))
D = xbmcgui.Dialog()
PROFILE = xbmcvfs.translatePath(xbmcaddon.Addon(ADDON_ID).getAddonInfo("profile"))
CACHE = os.path.join(PROFILE, "catalog.json")
DOWNLOADS = os.path.join(PROFILE, "downloads")
MAX_CACHE = 20 * 1024 * 1024
MAX_ZIP = 50 * 1024 * 1024
EXEC = xbmc.executeJSONRPC
CATEGORIES = ["Movies", "TV Series", "Live TV", "Sports", "Documentaries",
              "Classic & Retro", "Kids & Family", "Music & Concerts", "Radio & Podcasts", "Other"]

def read_cache():
    try:
        if os.path.getsize(CACHE) > MAX_CACHE:
            return {}
        with open(CACHE, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}

def write_cache(data):
    body = json.dumps(data, ensure_ascii=False)
    if len(body.encode("utf-8")) > MAX_CACHE:
        raise RuntimeError("AIRx catalog reached its safe storage limit. Reduce the number of selected add-ons.")
    os.makedirs(PROFILE, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=PROFILE)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(body)
        os.replace(tmp, CACHE)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)

def route(action, **kw):
    return BASE + "?" + urlencode(dict(action=action, **kw))

def folder(title, action, **kw):
    item = xbmcgui.ListItem(label=title)
    item.setArt({"icon": "DefaultFolder.png"})
    xbmcplugin.addDirectoryItem(HANDLE, route(action, **kw), item, True)

def finish(success=True):
    xbmcplugin.endOfDirectory(HANDLE, succeeded=success, cacheToDisc=False)

def notify(message):
    D.notification("AIRx", message, xbmcgui.NOTIFICATION_INFO, 5000)

def root():
    folder("✦  GET WATCHING — Setup Wizard", "setup")
    folder("🌐  INTERNET SOURCE DISCOVERY & MANAGER", "internet_menu")
    folder("★  FIND REPOSITORIES ACROSS THE INTERNET", "featured_repositories")
    folder("▣  INSTALLED REPOSITORIES", "manage_repositories")
    folder("▤  INSTALLED VIDEO ADD-ONS", "manage_addons")
    folder("＋  AVAILABLE VIDEO ADD-ONS", "available_addons")
    folder("⌘  MEDIA SOURCES", "manage_sources")
    folder("＋  ADD MEDIA / NETWORK SOURCE", "add_source")
    folder("＋  INSTALL REPOSITORY ZIP FROM URL", "repo_url")
    folder("＋  INSTALL REPOSITORY ZIP FROM DEVICE", "repo_local")
    folder("↻  REFRESH ALL ENTERTAINMENT FEEDS", "refresh")
    folder("⌕  SEARCH EVERYTHING", "search")
    for category in CATEGORIES:
        folder("▶  " + category, "category", name=category)
    folder("♥  FAVORITES", "favorites")
    folder("▤  ALL INDEXED TITLES", "all")
    folder("⚙  AIRx SETTINGS", "settings")
    finish()

def setup():
    choices = ["Find compatible repositories across the internet",
               "Search GitHub manually",
               "Scan a website or repository index",
               "Add an internet playlist or podcast feed",
               "Manage internet sources",
               "Add public live TV directory",
               "Find radio stations",
               "Browse official Kodi add-ons",
               "Install repository ZIP from a URL",
               "Install repository ZIP from this device",
               "Manage installed repositories",
               "Manage installed video add-ons",
               "Install video add-ons from repositories",
               "Manage media/network sources",
               "Refresh all entertainment feeds"]
    actions = ["featured_repositories", "github_search", "scan_website",
               "add_internet_source", "manage_internet_sources", "add_public_tv",
               "radio_search", "official_addons", "repo_url", "repo_local",
               "manage_repositories", "manage_addons", "available_addons",
               "manage_sources", "refresh"]
    selected = D.select("AIRx — Get Watching", choices)
    if selected >= 0:
        dispatch(actions[selected])

def safe_install_command(path):
    if not isinstance(path, str) or '"' in path or "\n" in path or "\r" in path:
        raise ValueError("Unsafe installer path.")
    xbmc.executebuiltin('InstallFromZip("' + path + '")')

def validate_repository_zip(path):
    try:
        with zipfile.ZipFile(path, "r") as archive:
            if archive.testzip() is not None:
                raise ValueError("ZIP integrity check failed.")
            members = archive.infolist()
            if len(members) > 5000:
                raise ValueError("ZIP contains too many files.")
            candidates = []
            total_size = 0
            for member in members:
                normalized = member.filename.replace("\\", "/")
                if normalized.startswith("/") or any(p == ".." for p in normalized.split("/")):
                    raise ValueError("ZIP contains an unsafe path.")
                total_size += int(member.file_size or 0)
                if total_size > 180 * 1024 * 1024:
                    raise ValueError("ZIP expands beyond AIRx safety limits.")
                mode = (member.external_attr >> 16) & 0xFFFF
                if __import__("stat").S_ISLNK(mode):
                    raise ValueError("ZIP contains a symbolic link.")
                if normalized.rsplit("/", 1)[-1] == "addon.xml":
                    candidates.append(normalized)
            for manifest_path in candidates:
                parent = manifest_path.rsplit("/", 1)[0] if "/" in manifest_path else ""
                if parent and not parent.split("/")[-1].startswith("repository."):
                    continue
                root = ET.fromstring(archive.read(manifest_path))
                addon_id = root.attrib.get("id", "")
                if not re.fullmatch(r"repository\.[A-Za-z0-9._-]+", addon_id):
                    continue
                if root.find("extension[@point='xbmc.addon.repository']") is None:
                    continue
                if parent and parent.split("/")[-1] != addon_id:
                    continue
                return {"addon_id": addon_id, "name": root.attrib.get("name", addon_id),
                        "version": root.attrib.get("version", "unknown")}
    except (OSError, zipfile.BadZipFile, ET.ParseError) as exc:
        raise ValueError("Could not read a valid Kodi repository ZIP: " + str(exc)[:180])
    raise ValueError("ZIP does not contain a correctly structured Kodi repository add-on.")

def install_prepared_repository(path, description):
    details = validate_repository_zip(path)
    if not D.yesno("Install this repository?",
                   description + "\n\n" + details["name"] + "\n" +
                   details["addon_id"] + "  •  v" + details["version"] +
                   "\n\nRepository add-ons can install and run third-party code. Only continue if you trust this publisher."):
        return
    safe_install_command(path)
    D.ok("AIRx", "Kodi's native installer has been opened. Follow its installation prompt. When it finishes, return to AIRx and choose Installed Repositories or Refresh Feeds.")

def install_github_repository(full_name):
    info = inspect_repository(full_name)
    description = (full_name + "\n" + info["name"] + "\n" + info["addon_id"] +
                   "  •  v" + info["version"] + "\nGitHub stars: " +
                   str(info.get("stars", 0)) +
                   "\n\nAIRx verified the Kodi repository manifest. GitHub stars are not a security rating.")
    if not D.yesno("Install from GitHub?", description +
                   "\n\nThis downloads and installs third-party code. Install only if you trust the repository owner."):
        return
    path = package_repository(info, DOWNLOADS)
    safe_install_command(path)
    D.ok("AIRx", "The verified repository ZIP has been handed to Kodi's native installer. Complete the prompt, then return to AIRx and refresh the repository list.")

def github_search():
    query = D.input("Search GitHub for Kodi repositories", type=xbmcgui.INPUT_ALPHANUM)
    if not query:
        return
    try:
        results = search_repositories(query, 15)
        if not results:
            D.ok("AIRx", "No matching public GitHub projects were found. Try a broader search term.")
            return
        options = []
        for result in results:
            description = result.get("description") or "No description"
            options.append(result["full_name"] + "  •  ★" +
                           str(result["stars"]) + "  —  " + description[:90])
        selected = D.select("GitHub Kodi repository results", options)
        if selected < 0:
            return
        install_github_repository(results[selected]["full_name"])
    except GitHubError as exc:
        D.ok("AIRx — GitHub Search", str(exc))

def url_keyboard():
    value = D.input("Repository URL  •  HTTPS", type=xbmcgui.INPUT_ALPHANUM, defaultt="https://")
    if not value:
        return
    value = value.strip()
    if not value.lower().startswith("https://"):
        if value.lower().startswith("http://"):
            D.ok("AIRx", "For repository downloads, enter an HTTPS address.")
            return
        value = "https://" + value.lstrip("/")
    github_repo = parse_repository_url(value)
    if github_repo:
        try:
            install_github_repository(github_repo)
        except GitHubError as exc:
            D.ok("AIRx — GitHub", str(exc))
        return
    download_and_install(value)

def download_and_install(value):
    parsed = urlsplit(value)
    if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password:
        D.ok("AIRx", "Enter a valid HTTPS repository ZIP address.")
        return
    os.makedirs(DOWNLOADS, exist_ok=True)
    dest = os.path.join(DOWNLOADS, "repository-download.zip")
    try:
        request = Request(value, headers={"User-Agent": "AIRx-B07/1.0"})
        with urlopen(request, timeout=30) as response:
            if response.geturl().split(":", 1)[0].lower() != "https":
                raise ValueError("Download redirected away from HTTPS.")
            length = response.headers.get("Content-Length")
            if length and int(length) > MAX_ZIP:
                raise ValueError("ZIP exceeds 50 MB.")
            total = 0
            with open(dest + ".tmp", "wb") as out:
                while True:
                    chunk = response.read(65536)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > MAX_ZIP:
                        raise ValueError("ZIP exceeds 50 MB.")
                    out.write(chunk)
        os.replace(dest + ".tmp", dest)
        details = validate_repository_zip(dest)
        install_prepared_repository(dest, "Source URL: " + value + "\nAIRx verified a Kodi repository manifest.")
    except Exception as exc:
        try:
            if os.path.exists(dest + ".tmp"):
                os.remove(dest + ".tmp")
        except OSError:
            pass
        D.ok("AIRx", "Could not install that repository ZIP. Check the URL and compatibility.\n\n" + str(exc)[:260])

def local_zip():
    path = D.browseSingle(1, "Choose a Kodi repository ZIP", "files", mask=".zip")
    if not path or not xbmcvfs.exists(path):
        return
    try:
        details = validate_repository_zip(path)
        install_prepared_repository(path, "Selected ZIP: " + path)
    except Exception as exc:
        D.ok("AIRx", str(exc)[:300])



def internet_menu():
    choices = ["Find repositories across GitHub, GitLab and Codeberg",
               "Scan an independent website / Kodi repository index",
               "Add an M3U, PLS, XSPF or podcast feed",
               "Manage saved internet sources",
               "Add free public live TV playlist",
               "Find internet radio stations",
               "Browse official Kodi add-ons",
               "Search GitHub manually",
               "Install repository ZIP from a URL"]
    actions = ["featured_repositories", "scan_website", "add_internet_source",
               "manage_internet_sources", "add_public_tv", "radio_search",
               "official_addons", "github_search", "repo_url"]
    selected = D.select("AIRx — Internet Source Center", choices)
    if selected >= 0:
        dispatch(actions[selected])


def featured_repositories():
    """Search GitHub, GitLab and Codeberg; verify a Kodi repository archive before offering install."""
    query = D.input("Search all internet repository hosts", defaultt="Kodi repository")
    if not query:
        return
    found = []
    errors = []
    try:
        candidates = search_repositories(query, 10)
        for candidate in candidates[:8]:
            try:
                info = inspect_repository(candidate["full_name"])
                info.update({"provider": "GitHub", "description": candidate.get("description", ""),
                             "stars": candidate.get("stars", 0), "web_url": candidate.get("html_url", "")})
                found.append(info)
            except GitHubError:
                continue
    except GitHubError as exc:
        errors.append("GitHub: " + str(exc))
    try:
        external, external_errors = search_external_repositories(query, 6)
        found.extend(external)
        errors.extend(external_errors)
    except DiscoveryError as exc:
        errors.append(str(exc))
    if not found:
        detail = "\\n".join(errors[:3])
        D.ok("AIRx — Internet Repository Search",
             "No directly installable Kodi repository packages passed verification on GitHub, GitLab or Codeberg.\\n\\n" +
             (detail or "Try a broader query or scan a repository ZIP from an independent website."))
        return
    options = []
    for item in found[:20]:
        options.append(str(item.get("name") or item.get("addon_id")) +
                       "  •  " + str(item.get("provider")) +
                       "  •  " + str(item.get("full_name") or item.get("project_url") or "") +
                       "  •  v" + str(item.get("version", "?")))
    selected = D.select("Verified Kodi repositories — choose one to inspect/install", options)
    if selected < 0:
        return
    item = found[selected]
    description = (str(item.get("provider")) + "\\n" +
                   str(item.get("full_name") or item.get("project_url") or "") + "\\n" +
                   str(item.get("name")) + "  •  " + str(item.get("addon_id")) +
                   "  •  v" + str(item.get("version")) +
                   "\\n\\nAIRx found a Kodi repository manifest and checked the archive structure. This is not a malware scan. Only install publishers you trust.")
    if not D.yesno("Install verified repository?", description):
        return
    try:
        if item.get("provider") == "GitHub":
            path = package_repository(item, DOWNLOADS)
        else:
            path = package_external_repository(item, DOWNLOADS)
        safe_install_command(path)
        D.ok("AIRx", "Kodi's installer has opened the verified repository ZIP. Complete the installation, then return to AIRx and refresh repository feeds.")
    except (GitHubError, DiscoveryError, OSError, ValueError) as exc:
        D.ok("AIRx", "Repository preparation failed.\\n" + str(exc)[:240])


def scan_website():
    url = D.input("Website, addons.xml index or repository ZIP URL", defaultt="https://")
    if not url:
        return
    try:
        found = inspect_website(url.strip())
        options = [str(item.get("name") or item.get("addon_id")) +
                   "  •  " + str(item.get("addon_id")) +
                   "  •  v" + str(item.get("version")) for item in found]
        selected = D.select("AIRx verified repositories found on website", options)
        if selected < 0:
            return
        item = found[selected]
        if D.yesno("Install this website repository?",
                   str(item.get("name")) + "\\n" + str(item.get("zip_url")) +
                   "\\n\\nAIRx verified the repository add-on manifest and ZIP structure. It has not performed a full security audit."):
            download_and_install(item["zip_url"])
    except DiscoveryError as exc:
        D.ok("AIRx — Website Scanner", str(exc)[:300])


def _internet_sources(data=None):
    data = data if isinstance(data, dict) else read_cache()
    sources = data.get("_internet_sources", [])
    return [item for item in sources if isinstance(item, dict) and
            isinstance(item.get("url"), str) and isinstance(item.get("id"), str)] if isinstance(sources, list) else []


def _add_feed_url(url, name=None):
    rows, final_url = load_media_feed(url.strip())
    data = read_cache()
    sources = _internet_sources(data)
    ident = feed_id(final_url)
    label = (name or "").strip() or urlsplit(final_url).hostname or "Internet feed"
    item = {"id": ident, "url": final_url, "name": label[:100], "enabled": True,
            "last_checked": __import__("time").strftime("%Y-%m-%d %H:%M UTC", __import__("time").gmtime()),
            "last_count": len(rows)}
    sources = [source for source in sources if source.get("id") != ident]
    sources.append(item)
    data["_internet_sources"] = sources
    data[ident] = rows
    write_cache(data)
    notify("Added " + label[:55] + " — " + str(len(rows)) + " playable entries")
    return len(rows)


def add_internet_source():
    url = D.input("Playlist or podcast feed URL", defaultt="https://")
    if not url:
        return
    try:
        rows, final_url = load_media_feed(url.strip())
        name = D.input("Name this source", defaultt=urlsplit(final_url).hostname or "Internet feed")
        _add_feed_url(final_url, name)
    except DiscoveryError as exc:
        D.ok("AIRx — Add Internet Source", str(exc)[:280])


def add_public_tv():
    url = "https://iptv-org.github.io/iptv/index.m3u"
    if not D.yesno("Add public live TV directory?",
                   "AIRx will import publicly listed channel streams from IPTV-org. Some streams may be unavailable, region-restricted or subject to the broadcaster's terms. AIRx does not bypass restrictions. Add this playlist?"):
        return
    try:
        _add_feed_url(url, "Public Live TV Directory")
    except DiscoveryError as exc:
        D.ok("AIRx — Public Live TV", str(exc)[:280])


def manage_internet_sources():
    data = read_cache()
    sources = _internet_sources(data)
    if not sources:
        D.ok("AIRx", "No internet playlists or podcast feeds are saved yet. Add an M3U, PLS, XSPF or RSS feed first.")
        return
    options = [str(item.get("name") or item["url"]) +
               ("  •  ON" if item.get("enabled", True) else "  •  OFF") +
               "  •  " + str(item.get("last_count", 0)) + " items" for item in sources]
    selected = D.select("Saved internet sources", options)
    if selected < 0:
        return
    item = sources[selected]
    actions = ["Refresh this source now",
               "Disable source" if item.get("enabled", True) else "Enable source",
               "Remove saved source",
               "Open source URL"]
    action = D.select(str(item.get("name") or "Internet source"), actions)
    if action == 0:
        try:
            rows, final_url = load_media_feed(item["url"])
            data[item["id"]] = rows
            item["last_count"] = len(rows)
            item["last_checked"] = __import__("time").strftime("%Y-%m-%d %H:%M UTC", __import__("time").gmtime())
            write_cache(data)
            D.ok("AIRx", "Source refreshed.\\nPlayable entries: " + str(len(rows)))
        except DiscoveryError as exc:
            D.ok("AIRx", "Source refresh failed.\\n" + str(exc)[:220])
    elif action == 1:
        item["enabled"] = not bool(item.get("enabled", True))
        write_cache(data)
        notify("Internet source state updated")
    elif action == 2:
        if D.yesno("Remove internet source?", str(item.get("name")) + "\\nThis removes its saved catalog entries from AIRx." ):
            data["_internet_sources"] = [source for source in sources if source.get("id") != item["id"]]
            data.pop(item["id"], None)
            write_cache(data)
            notify("Internet source removed")
    elif action == 3:
        xbmc.executebuiltin('StartAndroidActivity("android.intent.action.VIEW","","' + item["url"] + '")')


def radio_search():
    query = D.input("Find a radio station", defaultt="")
    if not query:
        return
    try:
        stations = search_radio_stations(query, 25)
        if not stations:
            D.ok("AIRx — Radio", "No matching stations were returned.")
            return
        options = [s["name"] + "  •  " + s["country"] + "  •  " + s["codec"] +
                   ((" " + str(s["bitrate"]) + " kbps") if s["bitrate"] else "") for s in stations]
        selected = D.select("Internet radio stations", options)
        if selected >= 0:
            station = stations[selected]
            xbmc.Player().play(station["url"], xbmcgui.ListItem(label=station["name"]))
    except DiscoveryError as exc:
        D.ok("AIRx — Radio", str(exc)[:260])


def official_addons():
    xbmc.executebuiltin("ActivateWindow(addonbrowser,addons://all/")

def featured_repositories():
    internet_menu()

# legacy GitHub-only featured search is replaced by the multi-host finder.
def _legacy_featured_repositories():
    """Find compatible public Kodi repositories without requiring a typed GitHub query."""
    try:
        candidates = search_repositories("Kodi video add-on repository", 20)
        verified = []
        for candidate in candidates[:12]:
            try:
                info = inspect_repository(candidate["full_name"])
                verified.append({**candidate, **info})
                if len(verified) >= 8:
                    break
            except GitHubError:
                continue
        if not verified:
            D.ok("AIRx — Repository Finder",
                 "GitHub search completed, but no directly installable Kodi repository add-ons passed AIRx's compatibility check. Try Search GitHub Manually or enter an official repository ZIP URL.")
            return
        options = []
        for item in verified:
            summary = str(item.get("description") or "")[:65]
            options.append(str(item.get("name") or item.get("addon_id")) +
                           "  •  " + item["full_name"] +
                           "  •  ★" + str(item.get("stars", 0)) +
                           (("  —  " + summary) if summary else ""))
        selected = D.select("Compatible GitHub repositories — choose one to inspect/install", options)
        if selected < 0:
            return
        install_github_repository(verified[selected]["full_name"])
    except GitHubError as exc:
        D.ok("AIRx — Repository Finder", str(exc))

def manage_repositories():
    try:
        installed = repositories(EXEC)
    except Exception as exc:
        D.ok("AIRx", "Could not read Kodi's installed repository list.\n" + str(exc)[:200])
        return
    if not installed:
        D.ok("AIRx", "No third-party repositories are installed yet. Use Find Repositories on GitHub or Install ZIP from URL.")
        return
    options = []
    for item in installed:
        state = "Enabled" if item.get("enabled") else "Disabled"
        broken = "  • BROKEN" if item.get("broken") else ""
        options.append(str(item.get("name") or item.get("addonid")) +
                       "  •  v" + str(item.get("version") or "?") +
                       "  •  " + state + broken)
    selected = D.select("Installed repositories", options)
    if selected < 0:
        return
    item = installed[selected]
    addon_id = item.get("addonid", "")
    actions = ["Browse this repository's add-ons",
               "Enable repository" if not item.get("enabled") else "Disable repository",
               "Open Kodi add-on manager (update / uninstall)",
               "Refresh repository feeds now"]
    action = D.select(str(item.get("name") or addon_id), actions)
    if action == 0:
        xbmc.executebuiltin("ActivateWindow(addonbrowser,addons://" + addon_id + "/)")
    elif action == 1:
        try:
            set_enabled(EXEC, addon_id, not bool(item.get("enabled")))
            xbmc.executebuiltin("UpdateAddonRepos")
            notify("Repository state updated")
        except Exception as exc:
            D.ok("AIRx", "Kodi could not change this repository.\\n" + str(exc)[:200])
    elif action == 2:
        xbmc.executebuiltin("ActivateWindow(addonbrowser)")
    elif action == 3:
        xbmc.executebuiltin("UpdateAddonRepos")
        notify("Repository refresh requested")

def available_addons():
    try:
        available = available_video_addons(EXEC)
    except Exception as exc:
        D.ok("AIRx", "Could not read available repository add-ons. Try Refresh Repository Feeds first.\n" + str(exc)[:200])
        return
    if not available:
        if D.yesno("No available video add-ons listed",
                   "Refresh the installed repository catalogs now? When Kodi finishes, open Available Video Add-ons again."):
            xbmc.executebuiltin("UpdateAddonRepos")
        return
    options = []
    for item in available:
        summary = str(item.get("summary") or item.get("description") or "")[:75]
        options.append(str(item.get("name") or item.get("addonid")) +
                       "  •  v" + str(item.get("version") or "?") +
                       (("  —  " + summary) if summary else ""))
    selected = D.select("Available video add-ons", options)
    if selected < 0:
        return
    item = available[selected]
    addon_id = str(item.get("addonid") or "")
    if not re.fullmatch(r"[A-Za-z0-9._-]+", addon_id):
        D.ok("AIRx", "Kodi returned an invalid add-on ID.")
        return
    name = str(item.get("name") or addon_id)
    version = str(item.get("version") or "unknown")
    if not D.yesno("Install video add-on?",
                   name + "\n" + addon_id + "  •  v" + version +
                   "\n\nThis installs third-party code from an enabled repository. Continue only if you trust that repository and add-on publisher."):
        return
    xbmc.executebuiltin("InstallAddon(" + addon_id + ")")
    D.ok("AIRx", "Kodi has started the add-on installation. After it finishes, choose Refresh All Entertainment Feeds.")

def manage_addons():
    try:
        installed = addons(EXEC)
    except Exception as exc:
        D.ok("AIRx", "Could not read installed video add-ons.\n" + str(exc)[:200])
        return
    if not installed:
        D.ok("AIRx", "No installed video add-ons were found.")
        return
    options = []
    for item in installed:
        state = "Enabled" if item.get("enabled") else "Disabled"
        options.append(str(item.get("name") or item.get("addonid")) +
                       "  •  v" + str(item.get("version") or "?") + "  •  " + state)
    selected = D.select("Installed video add-ons", options)
    if selected < 0:
        return
    item = installed[selected]
    addon_id = item.get("addonid", "")
    actions = ["Enable add-on" if not item.get("enabled") else "Disable add-on",
               "Open Kodi add-on manager (settings / uninstall)"]
    action = D.select(str(item.get("name") or addon_id), actions)
    if action == 0:
        try:
            set_enabled(EXEC, addon_id, not bool(item.get("enabled")))
            notify("Add-on state updated")
        except Exception as exc:
            D.ok("AIRx", "Kodi could not change this add-on.\n" + str(exc)[:200])
    elif action == 1:
        xbmc.executebuiltin("ActivateWindow(addonbrowser)")

def manage_sources():
    try:
        sources = media_sources(EXEC, "video")
    except Exception as exc:
        D.ok("AIRx", "Could not read Kodi video sources.\n" + str(exc)[:200])
        return
    options = [str(item.get("label") or "Unnamed source") + "  —  " +
               str(item.get("file") or "") for item in sources]
    options.extend(["＋  Add a media / network source", "⚙  Open Kodi source manager"])
    selected = D.select("Video media sources", options)
    if selected < 0:
        return
    if selected >= len(sources):
        add_source()
    else:
        xbmc.executebuiltin("ActivateWindow(filemanager)")

def add_source():
    D.ok("AIRx", "Kodi's native source picker will open. Choose Add videos, browse a network location or enter a network path, then save the source. AIRx will list it here.")
    xbmc.executebuiltin("ActivateWindow(filemanager,add)")


def refresh():
    enabled = providers(EXEC)
    data = read_cache()
    sources = [source for source in _internet_sources(data) if source.get("enabled", True)]
    ids = list(enabled)
    if len(ids) > MAX_PROVIDERS:
        ids = ids[:MAX_PROVIDERS]
    if not ids and not sources:
        D.ok("AIRx", "No enabled video add-ons or saved internet feeds were found. Add a repository or playlist first.")
        return
    total_tasks = len(ids) + len(sources)
    if not D.yesno("Refresh all entertainment feeds",
                   "AIRx will scan " + str(len(ids)) + " Kodi video add-ons and " +
                   str(len(sources)) + " saved internet playlists. Continue?"):
        return
    monitor = xbmc.Monitor()
    progress = xbmcgui.DialogProgress()
    progress.create("AIRx — Refreshing Library", "Preparing source scan...")
    done = 0
    failed = 0
    total_items = 0
    try:
        tasks = [("addon", ident, enabled[ident]) for ident in ids]
        tasks += [("feed", source["id"], source.get("name") or source["url"]) for source in sources]
        for i, (kind, ident, label) in enumerate(tasks):
            if monitor.abortRequested() or progress.iscanceled():
                break
            progress.update(int(i * 100 / max(1, total_tasks)), "Scanning " + str(label)[:80])
            try:
                if kind == "addon":
                    rows = index_provider(EXEC, ident,
                        lambda: monitor.abortRequested() or progress.iscanceled())
                    if rows is None:
                        break
                else:
                    source = next(item for item in sources if item["id"] == ident)
                    rows, final_url = load_media_feed(source["url"])
                    source["url"] = final_url
                    source["last_count"] = len(rows)
                    source["last_checked"] = __import__("time").strftime("%Y-%m-%d %H:%M UTC", __import__("time").gmtime())
                data[ident] = rows
                total_items += len(rows)
                done += 1
            except Exception:
                failed += 1
        data["_internet_sources"] = _internet_sources(data)
        write_cache(data)
    except Exception as exc:
        D.ok("AIRx", "Library refresh could not be saved.\\n" + str(exc)[:220])
    finally:
        progress.close()
    D.ok("AIRx — Library Refresh",
         "Sources scanned: " + str(done) + "\\nPlayable entries indexed: " +
         str(total_items) + "\\nSources unavailable: " + str(failed) +
         "\\n\\nSome providers limit what they expose. Streams may be region-restricted or unavailable.")

def catalog():
    data = read_cache()
    enabled = set(providers(EXEC))
    enabled.update(source["id"] for source in _internet_sources(data) if source.get("enabled", True))
    return merge(data, enabled)

def show(items):
    for item in items[:2000]:
        label = item["title"] + ((" (" + str(item["year"]) + ")") if item.get("year") else "")
        label += "   • " + str(len(item["sources"])) + " source(s)"
        folder(label, "play_options", key=group_id(item))
    if not items:
        notify("No indexed titles yet — install a video add-on and Refresh Feeds")
    finish()

def play_options(key):
    groups = catalog()
    item = next((g for g in groups if group_id(g) == key), None)
    if not item:
        return
    sources = item["sources"]
    names = providers(EXEC)
    for saved in _internet_sources():
        names[saved["id"]] = saved.get("name") or saved["url"]
    options = [names.get(source["provider"], source["provider"]) for source in sources]
    selected = D.select("Choose a source for " + item["title"], options)
    if selected < 0:
        return
    source = sources[selected]
    path = source.get("file", "")
    if not source_allowed(source.get("provider", ""), path, "file"):
        D.ok("AIRx", "This item does not have a supported playback address.")
        return
    xbmc.Player().play(path)

def dispatch(action):
    if action == "setup":
        setup()
    elif action == "internet_menu":
        internet_menu()
    elif action == "featured_repositories":
        featured_repositories()
    elif action == "scan_website":
        scan_website()
    elif action == "add_internet_source":
        add_internet_source()
    elif action == "manage_internet_sources":
        manage_internet_sources()
    elif action == "add_public_tv":
        add_public_tv()
    elif action == "radio_search":
        radio_search()
    elif action == "official_addons":
        official_addons()
    elif action == "github_search":
        github_search()
    elif action == "manage_repositories":
        manage_repositories()
    elif action == "manage_addons":
        manage_addons()
    elif action == "available_addons":
        available_addons()
    elif action == "manage_sources":
        manage_sources()
    elif action == "add_source":
        add_source()
    elif action == "repo_url":
        url_keyboard()
    elif action == "repo_local":
        local_zip()
    elif action == "refresh":
        refresh()
    elif action == "search":
        query = D.input("Search all indexed titles")
        if query:
            show(search(catalog(), query))
    elif action == "all":
        show(catalog())
    elif action == "category":
        name = ARGS.get("name", ["Other"])[0]
        show([item for item in catalog() if item.get("category") == name])
    elif action == "favorites":
        favorites = set(read_cache().get("_favorites", []))
        show([item for item in catalog() if group_id(item) in favorites])
    elif action == "play_options":
        play_options(ARGS.get("key", [""])[0])

def run():
    action = ARGS.get("action", ["root"])[0]
    if action == "root":
        root()
    else:
        dispatch(action)
        root()

if __name__ == "__main__":
    try:
        run()
    except Exception as exc:
        D.ok("AIRx", "This action could not be completed.\n" + str(exc)[:300])
        finish(False)
