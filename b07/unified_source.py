"""Classify user-entered sources and construct time-aligned TV guide cells."""
import re
from html.parser import HTMLParser
from urllib.parse import urlsplit, urljoin
def classify_input(value):
    value = str(value or "").strip()
    if not value:
        raise ValueError("Enter a title or source URL.")
    if not re.match(r"^[a-z][a-z0-9+.-]*://", value, re.I):
        if re.fullmatch(r"(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,}(?:/[^\s]*)?",value):
            value="https://"+value
        else:
            return "title",value
    parsed=urlsplit(value)
    if parsed.scheme.lower() not in ("https","http") or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Enter a valid HTTP(S) URL without credentials.")
    path=parsed.path.lower()
    if path.endswith((".m3u",".m3u8")):
        return "playlist",value
    if path.endswith((".xml",".xml.gz")) and not path.endswith(("addons.xml","addons.xml.gz")):
        return "guide",value
    if parsed.scheme.lower() != "https":
        raise ValueError("Repository and ZIP sources must use HTTPS.")
    if path.endswith(".zip"):
        return "zip",value
    if parsed.hostname in ("github.com","www.github.com") and len([x for x in path.split("/") if x])==2:
        return "github",value
    return "website",value

class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links=[]
    def handle_starttag(self, tag, attrs):
        if tag=="a":
            href=dict(attrs).get("href")
            if href and len(self.links)<150:
                self.links.append(href)

def website_zip_links(raw, url):
    parser=Links()
    parser.feed(raw.decode("utf-8","replace"))
    result=[]
    for href in parser.links:
        link=urljoin(url,href)
        p=urlsplit(link)
        if p.scheme=="https" and p.hostname and not p.username and not p.password and p.path.lower().endswith(".zip") and link not in result:
            result.append(link)
        if len(result)>=20:
            break
    return result

def guide_cells(programmes, start, count=4, duration=1800):
    """Show the programme occupying the largest portion of each displayed slot."""
    result=[]
    for i in range(count):
        a=start+i*duration
        b=a+duration
        choices=[p for p in programmes if p["start"]<b and p["stop"]>a]
        p=max(choices,key=lambda p:min(b,p["stop"])-max(a,p["start"])) if choices else None
        result.append({"start":a,"stop":b,"programme":p})
    return result
