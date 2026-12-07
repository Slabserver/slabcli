import hashlib
import json
import os
import re

import requests

from slabcli.common.cli import Abort

USER_AGENT = "slabcli (https://github.com/Slabserver/slabcli)"  # Paper's API turns away requests from unnamed tools
PAPER_API = "https://fill.papermc.io/v3/projects/paper"
GITHUB_API = "https://api.github.com/repos/"
LOADERS = {"paper": ["paper", "spigot", "bukkit"], "proxy": ["bungeecord", "waterfall"]}  # Modrinth's names for each


def get(url, **kwargs):
    """GET a URL and return its response, e.g. get(PAPER_API).json(). If the request fails, SlabCLI stops with the
    reason - `bump plugins` catches that, so one broken source doesn't stop the other plugins being checked."""
    headers = {"User-Agent": USER_AGENT, **kwargs.pop("headers", {})}
    try:
        response = requests.get(url, headers=headers, timeout=30, **kwargs)
        response.raise_for_status()
    except requests.RequestException as e:
        raise Abort(f"Couldn't fetch {url}: {e}")
    return response


def paper_versions():
    """Return every Minecraft version Paper has builds for, newest first, e.g. ['26.3', '26.3-rc-3', '26.2', ...]."""
    return [version for family in get(PAPER_API).json()["versions"].values() for version in family]


def newest_paper_version():
    """Return the newest Minecraft version Paper has builds for, e.g. '26.3' - skipping release candidates and
    pre-releases like '26.4-rc-1', which can still be picked with --version."""
    for version in paper_versions():
        if "-" not in version:
            return version
    raise Abort("Paper's API doesn't list any Minecraft versions")


def paper_build(version, stable=False):
    """Return the newest Paper build for a Minecraft version, as {version, build, channel, url, filename, sha256, java}
    - java being the oldest Java it runs on. Builds of any channel count unless stable is set, as a new Minecraft
    version's builds are ALPHA and then BETA for its first few weeks, before they're STABLE.

    The newest STABLE build is found from the list of builds, as builds/latest ignores its channel option."""
    versions = paper_versions()
    if version not in versions:
        raise Abort(f"Paper has no builds for Minecraft {version} - its newest versions are {', '.join(versions[:4])}")
    url = f"{PAPER_API}/versions/{version}"
    java = get(url).json()["version"]["java"]["version"]["minimum"]
    if stable:
        builds = get(f"{url}/builds", params={"channel": "STABLE"}).json()  # newest first
        if not builds:
            raise Abort(f"Paper {version} has no STABLE builds yet - leave out --stable to use its ALPHA/BETA builds")
        build = builds[0]
    else:
        build = get(f"{url}/builds/latest").json()
    download = build["downloads"]["server:default"]
    return {"version": version, "build": build["id"], "channel": build["channel"], "url": download["url"],
            "filename": download["name"], "sha256": download["checksums"]["sha256"], "java": java}


def find_paper_build(version, sha256):
    """Return which of a Minecraft version's Paper builds has this sha256, as (build, channel), e.g. (262, 'STABLE') -
    or None if it isn't one of Paper's builds. Paper's .jars don't say which build they are, so this tells us."""
    try:
        builds = get(f"{PAPER_API}/versions/{version}/builds").json()
    except Abort:
        return None
    for build in builds:
        if build["downloads"]["server:default"]["checksums"]["sha256"] == sha256:
            return build["id"], build["channel"]
    return None


def github_release(repo, asset=None):
    """Return the .jar from a GitHub repo's newest release (prereleases aren't counted), as {version, url, filename,
    sha256} - picking the file whose name matches the asset regex, or else the release's only .jar. sha256 is None
    for files uploaded before GitHub started recording one."""
    release = get(f"{GITHUB_API}{repo}/releases/latest").json()
    jars = [file for file in release["assets"]
            if (re.fullmatch(asset, file["name"]) if asset else file["name"].endswith(".jar"))]
    if len(jars) != 1:
        names = ", ".join(file["name"] for file in release["assets"]) or "none"
        raise Abort(f"{repo}'s release {release['tag_name']} has {len(jars)} files matching {asset or '*.jar'} - "
                    f"plugins.yml's asset should pick one of its files: {names}")
    digest = jars[0].get("digest") or ""
    return {"version": release["tag_name"], "url": jars[0]["browser_download_url"], "filename": jars[0]["name"],
            "sha256": digest.removeprefix("sha256:") if digest.startswith("sha256:") else None}


def find_github_release(repo, filename, sha256):
    """Return the tag of a GitHub repo's release whose `filename` file has this sha256, e.g. 'build/b2112' - or None
    if none of its last 50 releases has it."""
    try:
        releases = get(f"{GITHUB_API}{repo}/releases", params={"per_page": 50}).json()
    except Abort:
        return None
    for release in releases:
        for file in release["assets"]:
            if file["name"] == filename and file.get("digest") == f"sha256:{sha256}":
                return release["tag_name"]
    return None


def modrinth_version(slug, platform, mc_version):
    """Return the newest version of a Modrinth project that's marked as working on a Minecraft version and platform
    ('paper' or 'proxy'), as {version, type, url, filename, sha512} - or None if there isn't one yet. type is release,
    beta or alpha, and all of them count, as some projects (like Pl3xMap) only publish betas."""
    versions = get(f"https://api.modrinth.com/v2/project/{slug}/version",
                   params={"loaders": json.dumps(LOADERS[platform]), "game_versions": json.dumps([mc_version])}).json()
    if not versions:
        return None
    version = versions[0]  # newest first
    file = next((file for file in version["files"] if file["primary"]), version["files"][0])
    return {"version": version["version_number"], "type": version["version_type"], "url": file["url"],
            "filename": file["filename"], "sha512": file["hashes"]["sha512"]}


def spigot_version(resource_id):
    """Return the newest version of a SpigotMC resource, e.g. '2.10.3'. This works for paid plugins too, though only a
    logged-in browser can download those."""
    resource = get("https://api.spigotmc.org/simple/0.2/index.php", params={"action": "getResource", "id": resource_id})
    return str(resource.json()["current_version"])


def download(url, folder, filename=None, checksum=None):
    """Download a file into folder and return its path, naming it filename or else the name it's sent with. checksum
    is an optional (algorithm, hash) pair, e.g. ("sha256", "b2d2...") - a download that doesn't match it stops here,
    so a broken or tampered file is never installed."""
    response = get(url, stream=True)
    path = os.path.join(folder, os.path.basename(filename or download_name(response)) or "download.jar")
    h = hashlib.new(checksum[0]) if checksum else None
    try:
        with open(path, "wb") as f:
            for chunk in response.iter_content(chunk_size=65536):
                f.write(chunk)
                if h:
                    h.update(chunk)
    except requests.RequestException as e:
        raise Abort(f"Couldn't download {url}: {e}")
    if h and h.hexdigest() != checksum[1]:
        raise Abort(f"{os.path.basename(path)} from {url} doesn't match its {checksum[0]} checksum")
    return path


def download_name(response):
    """Return the filename a download is sent with: from its Content-Disposition header (e.g. spark's
    'spark-1.10.197-bungeecord.jar'), or else the end of the URL it came from."""
    match = re.search(r'filename="?([^";]+)', response.headers.get("Content-Disposition", ""))
    return match.group(1) if match else response.url.split("?")[0].rstrip("/").split("/")[-1]
