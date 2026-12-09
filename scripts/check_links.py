#!/usr/bin/env python3
"""Check current README/HTML destinations without crawling historical review docs."""
import argparse
import base64
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import unquote, urlsplit, quote
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.name
class HTMLLinks(HTMLParser):
    def __init__(self):
        super().__init__(); self.links = []; self.ids = set()
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if attrs.get("id"): self.ids.add(attrs["id"])
        for key in ("href", "src"):
            if attrs.get(key): self.links.append(attrs[key])
        if attrs.get("srcset"):
            self.links.extend(part.strip().split()[0] for part in attrs["srcset"].split(","))

def markdown_anchors(text):
    anchors = set(); counts = {}
    for title in re.findall(r"^#{1,6}\s+(.+?)\s*#*\s*$", text, re.M):
        title = re.sub(r"[^\w\- ]", "", title.lower()).replace(" ", "-")
        n = counts.get(title, 0); counts[title] = n + 1
        anchors.add(title if not n else f"{title}-{n}")
    return anchors

def check_file(path, fragment):
    if path.is_dir(): path = path / "README.md"
    if not path.is_file(): raise ValueError(f"Missing local file: {path.relative_to(ROOT)}")
    if fragment:
        text = path.read_text()
        if path.suffix == ".html":
            parser = HTMLLinks(); parser.feed(text); anchors = parser.ids
        else: anchors = markdown_anchors(text)
        if fragment not in anchors: raise ValueError(f"Missing anchor: {path.relative_to(ROOT)}#{fragment}")

cache = {}
def github_check(url):
    parts = urlsplit(url); segments = unquote(parts.path).strip("/").split("/")
    if len(segments) < 2: return
    owner, repo = segments[:2]
    rest = segments[2:]; path = "README.md" if parts.fragment else ""
    if rest and rest[0] in {"blob", "tree"} and len(rest) >= 3:
        if rest[1] != "main": raise ValueError(f"Unexpected reference branch in portfolio link: {url}")
        path = "/".join(rest[2:])
    elif rest: return  # Issue and Actions URLs are navigation, not source destinations.
    if owner == "ellehelvig" and repo == REPO:
        check_file(ROOT / (path or "README.md"), parts.fragment); return
    api = f"https://api.github.com/repos/{owner}/{repo}" + (f"/contents/{quote(path)}?ref=main" if path else "")
    if api not in cache:
        headers = {"User-Agent": "portfolio-link-check", "Accept": "application/vnd.github+json"}
        if os.environ.get("GITHUB_TOKEN"): headers["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
        with urlopen(Request(api, headers=headers), timeout=20) as response: cache[api] = json.load(response)
    if parts.fragment:
        result = cache[api]
        text = base64.b64decode(result["content"]).decode()
        if parts.fragment not in markdown_anchors(text): raise ValueError(f"Missing published anchor: {url}")

args = argparse.ArgumentParser(); args.add_argument("--external", action="store_true"); options = args.parse_args()
errors = []; checked = 0
for source in [ROOT / "README.md", ROOT / "index.html"]:
    if not source.exists(): continue
    text = source.read_text(); parser = HTMLLinks(); parser.feed(text)
    links = parser.links
    if source.suffix == ".md": links += re.findall(r"\[[^\]]*\]\(([^)]+)\)", text)
    for link in sorted(set(links)):
        parts = urlsplit(link)
        try:
            if parts.scheme in {"mailto", "data"}: continue
            if parts.scheme or parts.netloc:
                if parts.hostname == "github.com":
                    segments = parts.path.strip("/").split("/")
                    if options.external or segments[:2] == ["ellehelvig", REPO]: github_check(link)
                elif parts.hostname == "ellehelvig.github.io" and REPO == "ellehelvig.github.io" and not parts.path.startswith(("/peopleops-resolution-agent", "/hr-ai-transformation-playbook")):
                    check_file(ROOT / (unquote(parts.path).lstrip("/") or "index.html"), parts.fragment)
                continue
            check_file(source.parent / (unquote(parts.path) or source.name), parts.fragment)
            checked += 1
        except Exception as error: errors.append(f"{source.name}: {link}: {error}")
if errors:
    print("\n".join(errors)); sys.exit(1)
print(f"Checked {checked} local destinations" + (" and published GitHub source destinations" if options.external else ""))
