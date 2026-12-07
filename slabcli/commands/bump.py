import os
import re
import tempfile
from urllib.parse import urlparse

from slabcli import config
from slabcli.commands import power
from slabcli.common.cli import Abort, abort_cli, clifmt
from slabcli.common.utils import file_checksum
from slabcli.core import jars, ptero, sources, sync

PROXY = "proxy"  # the BungeeCord server - every other server runs Paper
BUNGEECORD = "SpigotMC/BungeeCord"  # the GitHub repo that each BungeeCord build is released in, as BungeeCord.jar
OUTCOME_COLORS = {"bump": clifmt.GREEN, "up to date": clifmt.LIGHT_GRAY, "skip": clifmt.WARNING}  # compare_jar's outcomes


def add_arguments(parser):
    """Add the options for `slabcli bump`."""
    parser.add_argument('kind', choices=['servers', 'plugins'], help='update the Paper/BungeeCord server .jars, or the plugins')
    parser.add_argument('target', choices=['production', 'staging'], help='servers to update')
    parser.add_argument('--dry-run', '-y', action='store_true', help='skip prompts, and only show what would be updated. Useful for writing to log files.')
    parser.add_argument('--version', help='servers: the Minecraft version to move Paper to, e.g. 26.4 (by default, the newest one Paper has builds for)')
    parser.add_argument('--stable', action='store_true', help="servers: only use Paper's STABLE builds, not the experimental ALPHA/BETA builds a new Minecraft version starts with")
    parser.add_argument('--file', nargs='+', metavar='JAR', help='plugins: install these .jar files (e.g. paid plugins downloaded from Spigot) on every server that has that plugin, instead of checking plugins.yml')

def run(args):
    """Bump the target's server .jars or its plugins, depending on whether `slabcli bump servers` or `bump plugins` ran."""
    if (args.kind == "servers" and args.file) or (args.kind == "plugins" and (args.version or args.stable)):
        raise Abort("--version and --stable are for `slabcli bump servers`, and --file is for `slabcli bump plugins`")
    servers = power.get_servers(args.target)
    folders = get_server_folders(args.target, servers)
    if args.kind == "servers":
        bump_servers(args, servers, folders)
    else:
        bump_plugins(args, servers, folders)

def get_server_folders(env, servers):
    """Return {name: server folder} for an environment's {name: uuid} servers - checking that each is a server UUID with
    a folder first, as a blank or mistyped one would point at the wrong files."""
    folders = {}
    for name, server_id in servers.items():
        folder = sync.PTERO_ROOT + str(server_id)
        if not sync.SERVER_UUID.fullmatch(str(server_id)) or not os.path.isdir(folder):
            raise Abort(f"Cannot bump: no server folder found for servers.{env}.{name} in config.yml ({server_id!r})")
        folders[name] = folder
    return folders

def platform(name):
    """Return which kind of plugins a server loads: 'proxy' (BungeeCord) for the proxy, or 'paper' for the rest."""
    return "proxy" if name == PROXY else "paper"

def label(env, names):
    """Return how servers are named in output, e.g. 'test-survival, test-resource' for Staging's survival and resource."""
    return ", ".join(ptero.LABELS[env] + name for name in names)


def bump_servers(args, servers, folders):
    """Move the target's Paper servers to Paper's newest build (for --version's Minecraft version, if given), and its
    proxy to BungeeCord's newest build: show what would change, check it's wanted, then switch any server that needs a
    newer Java, replace the .jars, and confirm what changed."""
    version = args.version or sources.newest_paper_version()
    paper = sources.paper_build(version, args.stable)
    paper["name"] = f"Paper {version} build {paper['build']} ({paper['channel']})"
    bungeecord = sources.github_release(BUNGEECORD, "BungeeCord.jar")
    bungeecord["name"] = "BungeeCord " + bungeecord["version"].replace("build/b", "build ")

    # Step 1: work out which server .jars are changing, and which servers need a newer Java (Docker image) for them
    jar_changes = {}  # {server: (its .jar, which build it is now, the new build)}
    for name, folder in folders.items():
        jar = os.path.join(folder, "bungeecord.jar" if name == PROXY else "server.jar")
        new = bungeecord if name == PROXY else paper
        sha256 = file_checksum(jar) if os.path.isfile(jar) else None
        if sha256 != new["sha256"]:
            jar_changes[name] = (jar, describe_server_jar(name, jar, sha256), new)
    image_changes = get_image_changes(args.target, servers, paper)  # {server: (old image, new image)}

    # Step 2: show what would change
    print(clifmt.WHITE + f"Newest builds: {paper['name']} for the Paper servers, {bungeecord['name']} for the proxy")
    if paper["channel"] != "STABLE":
        print(clifmt.YELLOW + f"{paper['name']} is an experimental build - test it on Staging before it goes to "
                              "Production (--stable only uses STABLE builds)")
    for name in folders:
        if name in jar_changes:
            jar, old, new = jar_changes[name]
            print(clifmt.GREEN + f"  {label(args.target, [name])}: {os.path.basename(jar)} {old} → {new['name']}")
        else:
            print(clifmt.LIGHT_GRAY + f"  {label(args.target, [name])}: up to date")
    for name, (old, new) in image_changes.items():
        print(clifmt.GREEN + f"  {label(args.target, [name])}: Docker image {old} → {new}, as {paper['name']} needs "
                             f"Java {paper['java']}")
    if not jar_changes and not image_changes:
        print(clifmt.GREEN + f"✅ The {args.target.capitalize()} servers are up to date")
        return
    if args.dry_run:
        print(clifmt.YELLOW + "Dry run, so nothing was changed")
        return

    # Step 3: check it's wanted, switch the Docker images (a newer Java still runs the old .jars), then download each
    # new .jar once and put it in place
    confirm(args, f"Bump the {args.target.capitalize()} servers?")
    for name, (old, new) in image_changes.items():
        print(f"Switching {label(args.target, [name])} to {new}")
        ptero.set_image(servers[name], new)
    with tempfile.TemporaryDirectory(prefix="slabcli-") as download_folder:
        downloads = {}
        for name, (jar, old, new) in jar_changes.items():
            if new["name"] not in downloads:
                checksum = ("sha256", new["sha256"]) if new["sha256"] else None
                downloads[new["name"]] = sources.download(new["url"], download_folder, new["filename"], checksum)
                new["sha256"] = file_checksum(downloads[new["name"]])  # to check the installed .jars against below
            print(f"Replacing {label(args.target, [name])}'s {os.path.basename(jar)} with {new['name']}")
            jars.install_jar(downloads[new["name"]], jar)

    # Step 4: confirm what changed, by checking each server's .jar and Docker image again
    for name, (jar, old, new) in jar_changes.items():
        if os.path.isfile(jar) and file_checksum(jar) == new["sha256"]:
            print(clifmt.GREEN + f"✅ {label(args.target, [name])}: {old} → {new['name']}")
        else:
            print(clifmt.FAIL + f"❌ {label(args.target, [name])}: {os.path.basename(jar)} isn't {new['name']} - check its folder")
    for name, (old, new) in image_changes.items():
        if ptero.get_image(servers[name]) == new:
            print(clifmt.GREEN + f"✅ {label(args.target, [name])}: Docker image {old} → {new}")
        else:
            print(clifmt.FAIL + f"❌ {label(args.target, [name])}: Docker image isn't {new} - check it in the panel")
    offer_restart(args.target, {name: servers[name] for name in folders if name in jar_changes or name in image_changes})

def describe_server_jar(name, jar, sha256):
    """Return which build a server .jar is, e.g. 'Paper 26.2 build 135 (STABLE)' or 'BungeeCord build 2112' - found by
    matching its sha256 against Paper's builds or BungeeCord's releases, as the .jars don't say."""
    if sha256 is None:
        return "no .jar"
    if name == PROXY:
        tag = sources.find_github_release(BUNGEECORD, "BungeeCord.jar", sha256)
        return "BungeeCord " + (tag.replace("build/b", "build ") if tag else "(unknown build)")
    version = jars.minecraft_version(jar)
    build = sources.find_paper_build(version, sha256) if version else None
    return f"Paper {version} build {build[0]} ({build[1]})" if build else f"Paper {version or '?'} (unknown build)"

def get_image_changes(env, servers, paper):
    """Return {server: (old image, new image)} for the Paper servers whose Docker image has an older Java than the
    new Paper build needs, each switching to its egg's image for that Java (or the next newest). Stops before anything
    has changed if an egg doesn't have one."""
    changes = {}
    for name, server_id in servers.items():
        if name == PROXY:
            continue
        image = ptero.get_image(server_id)
        java = java_version(image)
        if java is None:
            print(clifmt.WARNING + f"Can't tell which Java {label(env, [name])} runs from its image ({image}) - "
                                   f"{paper['name']} needs Java {paper['java']}")
        elif java < paper["java"]:
            images = sorted((java_version(new), new) for new in ptero.get_egg_images(server_id).values()
                            if (java_version(new) or 0) >= paper["java"])
            if not images:
                raise Abort(f"{label(env, [name])} runs Java {java}, but {paper['name']} needs Java {paper['java']}, "
                            "and its egg has no Docker image for that - ask a panel admin to add one")
            changes[name] = (image, images[0][1])
    return changes

def java_version(image):
    """Return a Docker image's Java version, from the 'java_25' in names like 'ghcr.io/pterodactyl/yolks:java_25' - or
    None if its name doesn't say."""
    match = re.search(r"java_?(\d+)", image or "")
    return int(match.group(1)) if match else None


def bump_plugins(args, servers, folders):
    """Bump the target's plugins: find which servers have each one, check its source in plugins.yml (or the --file
    .jars) for a newer .jar, show what would change, check it's wanted, then replace the .jars and confirm what
    changed."""
    mc_version = get_minecraft_version(args.target, folders)
    installed = {name: jars.installed_plugins(folder, platform(name)) for name, folder in folders.items()}
    print(clifmt.WHITE + f"Checking the {args.target.capitalize()} servers' plugins, for Minecraft {mc_version}:")

    with tempfile.TemporaryDirectory(prefix="slabcli-") as download_folder:
        # Step 1: find each plugin's new .jar, and compare it with the servers' installed .jars
        if args.file:
            bumps = check_files(args.target, installed, args.file)
        else:
            bumps = check_sources(args.target, installed, mc_version, download_folder)
        if not bumps:
            print(clifmt.GREEN + "✅ There are no plugins to bump")
            return
        if args.dry_run:
            print(clifmt.YELLOW + "Dry run, so nothing was changed")
            return

        # Step 2: check it's wanted, then put each new .jar in place of the old one
        names = list(dict.fromkeys(bump["name"] for bump in bumps))  # each plugin once, in the order checked
        confirm(args, f"Bump {', '.join(names)} on the {args.target.capitalize()} servers?")
        for bump in bumps:
            dest = os.path.join(folders[bump["server"]], "plugins", os.path.basename(bump["jar"]))
            jars.install_jar(bump["jar"], dest, bump["paths"])

    # Step 3: confirm what changed, by reading the bumped servers' plugins again
    check_plugin_bumps(args.target, folders, bumps)
    bumped = {bump["server"] for bump in bumps}
    offer_restart(args.target, {name: servers[name] for name in folders if name in bumped})

def get_minecraft_version(env, folders):
    """Return the Minecraft version the target's Paper servers run, from their server.jar - plugins must be marked as
    working on it. Stops if they don't all run the same version, as their server .jars need bumping first."""
    versions = {name: jars.minecraft_version(os.path.join(folder, "server.jar"))
                for name, folder in folders.items() if name != PROXY}
    if len(set(versions.values())) != 1 or None in versions.values():
        found = ", ".join(f"{label(env, [name])} {version or 'unknown'}" for name, version in versions.items())
        raise Abort(f"Cannot bump plugins: the Paper servers' server.jar files must all run the same Minecraft "
                    f"version, but they run: {found} - try `slabcli bump servers {env}` first")
    return next(iter(versions.values()))

def check_sources(env, installed, mc_version, download_folder):
    """Check each plugins.yml plugin that's installed against its source, printing what's found, and return the bumps
    to make - one for each server whose .jar of a plugin isn't its source's newest."""
    plugin_sources = config.load_plugin_sources()
    bumps, missing = [], []
    for name, source in plugin_sources.items():
        copies = {server: plugins[name.lower()] for server, plugins in installed.items() if name.lower() in plugins}
        if not copies:
            missing.append(name)
        elif "spigot" in source:
            check_spigot(env, name, source["spigot"], copies)
        else:
            for plugin_platform in ("proxy", "paper"):
                platform_copies = {server: copies[server] for server in copies if platform(server) == plugin_platform}
                if not platform_copies:
                    continue
                try:
                    candidate = get_candidate(name, source, plugin_platform, mc_version, download_folder)
                except Abort as e:
                    print(clifmt.WARNING + f"  {name}: {e}")
                    continue
                bumps += check_candidate(env, name, candidate, platform_copies)

    listed = {name.lower() for name in plugin_sources}
    unlisted = {plugin["name"] for plugins in installed.values() for key, plugin in plugins.items() if key not in listed}
    if unlisted:
        print(clifmt.LIGHT_GRAY + f"Not in plugins.yml, so left as they are: {', '.join(sorted(unlisted, key=str.lower))}")
    if missing:
        print(clifmt.LIGHT_GRAY + f"In plugins.yml, but not on any {env.capitalize()} server: {', '.join(missing)}")
    return bumps

def get_candidate(name, source, plugin_platform, mc_version, download_folder):
    """Download a plugin's newest .jar for a platform ('paper' or 'proxy') from its plugins.yml source, returning
    {jar, sha256, info, source} - info being the .jar's own plugin name and version for that platform, or None if it
    isn't a plugin for it. Stops (for this plugin) if its source has no .jar for the Minecraft version."""
    folder = os.path.join(download_folder, f"{name}-{plugin_platform}")  # its own folder, so .jars can't share a name
    os.makedirs(folder)
    if "modrinth" in source:
        version = sources.modrinth_version(source["modrinth"], plugin_platform, mc_version)
        if not version:
            kind = "BungeeCord" if plugin_platform == "proxy" else "Paper"
            raise Abort(f"no {kind} release on Modrinth is marked as working on Minecraft {mc_version} yet")
        jar = sources.download(version["url"], folder, version["filename"], ("sha512", version["sha512"]))
        described = "modrinth" if version["type"] == "release" else f"modrinth {version['type']}"
    elif "github" in source:
        release = sources.github_release(source["github"], source.get("asset"))
        checksum = ("sha256", release["sha256"]) if release["sha256"] else None
        jar = sources.download(release["url"], folder, release["filename"], checksum)
        described = "github"
    else:
        jar = sources.download(source["url"], folder)
        described = urlparse(source["url"]).hostname  # e.g. ci.dmulloy2.net
    return {"jar": jar, "sha256": file_checksum(jar), "info": jars.plugin_info(jar, plugin_platform), "source": described}

def check_spigot(env, name, resource_id, copies):
    """Print whether a paid plugin's installed copies ({server: plugin}) are its newest version on Spigot. Only a
    logged-in browser can download it, so it's then installed with --file."""
    try:
        newest = sources.spigot_version(resource_id)
    except Abort as e:
        print(clifmt.WARNING + f"  {name}: {e}")
        return
    versions = sorted({plugin["version"] for plugin in copies.values()})
    if any(is_older(version, newest) for version in versions):
        print(clifmt.OKCYAN + f"  {name} on {label(env, copies)}: {newest} is out (installed: {', '.join(versions)}) - "
                              f"download it from https://www.spigotmc.org/resources/{resource_id}/ then run "
                              f"`slabcli bump plugins {env} --file <jar>`")
    else:
        print(clifmt.LIGHT_GRAY + f"  {name} on {label(env, copies)}: up to date ({', '.join(versions)})")

def check_files(env, installed, files):
    """Check .jar files given with --file against the servers' installed plugins, printing what's found, and return the
    bumps to make. A .jar counts on every platform it's a plugin for, as one (like PremiumVanish) can be both a Paper
    and a BungeeCord plugin."""
    bumps = []
    for path in files:
        infos = {plugin_platform: jars.plugin_info(path, plugin_platform) for plugin_platform in ("proxy", "paper")}
        if not os.path.isfile(path) or not any(infos.values()):
            raise Abort(f"{path} isn't a Paper or BungeeCord plugin .jar")
        candidate = {"jar": path, "sha256": file_checksum(path), "source": os.path.basename(path)}
        found = False
        for plugin_platform, info in infos.items():
            if not info:
                continue
            key = info["name"].lower()
            copies = {server: plugins[key] for server, plugins in installed.items()
                      if platform(server) == plugin_platform and key in plugins}
            if copies:
                found = True
                bumps += check_candidate(env, info["name"], dict(candidate, info=info), copies)
        if not found:
            name = next(info["name"] for info in infos.values() if info)
            print(clifmt.WARNING + f"  {name}: not on any {env.capitalize()} server, so there's nothing to replace")
    return bumps

def check_candidate(env, name, candidate, copies):
    """Compare a plugin's new .jar with its installed copies on one platform ({server: plugin}), printing a line for
    each outcome, and return the bumps to make."""
    bumps, outcomes = [], {}
    for server, plugin in copies.items():
        outcome, message = compare_jar(server, plugin, candidate)
        outcomes.setdefault((outcome, message), []).append(server)
        if outcome == "bump":
            bumps.append({"server": server, "name": plugin["name"], "old": plugin["version"],
                          "new": candidate["info"]["version"], "jar": candidate["jar"], "sha256": candidate["sha256"],
                          "paths": plugin["paths"]})
    for (outcome, message), servers in outcomes.items():
        print(OUTCOME_COLORS[outcome] + f"  {name} on {label(env, servers)}: {message}")
    return bumps

def compare_jar(server, plugin, candidate):
    """Return whether a server's installed plugin should be bumped to a new .jar - 'bump', 'up to date' or 'skip' - and
    a message saying why.

    The new .jar must be the same plugin, for the same platform (candidate's info is None if it isn't one, e.g. a
    Bukkit-only .jar for the proxy), and a version that's older isn't installed - e.g. from a source that lags behind
    the one the plugin was installed from."""
    new, source = candidate["info"], candidate["source"]
    if new is None:
        return "skip", f"not bumped, as {source}'s .jar isn't a {'BungeeCord' if server == PROXY else 'Paper'} plugin"
    if new["name"].lower() != plugin["name"].lower():
        return "skip", f"not bumped, as {source}'s .jar is {new['name']}, not {plugin['name']}"
    if len(plugin["paths"]) == 1 and file_checksum(plugin["paths"][0]) == candidate["sha256"]:
        return "up to date", f"up to date ({plugin['version']})"
    if is_older(new["version"], plugin["version"]):
        return "skip", f"not bumped, as the installed {plugin['version']} is newer than {source}'s {new['version']}"
    return "bump", f"{plugin['version']} → {new['version']} ({source})"

def is_older(version, than):
    """Return True if a version is older than another, comparing just the numbers in them in order - e.g. 5.5.71 is
    older than 5.5.92, and 26.2-556 than 26.3-557 - as plugins write their versions in too many ways to do more."""
    return [int(n) for n in re.findall(r"\d+", version)] < [int(n) for n in re.findall(r"\d+", than)]

def check_plugin_bumps(env, folders, bumps):
    """Read the bumped servers' plugins again, printing ✅ for each plugin that's now on its new .jar (with no old .jar
    left) or ❌ if not - so the output confirms what changed, not just what was meant to."""
    now = {server: jars.installed_plugins(folders[server], platform(server)) for server in {b["server"] for b in bumps}}
    results = {}
    for bump in bumps:
        plugin = now[bump["server"]].get(bump["name"].lower())
        ok = plugin is not None and len(plugin["paths"]) == 1 and file_checksum(plugin["paths"][0]) == bump["sha256"]
        results.setdefault((ok, bump["name"], bump["old"], bump["new"]), []).append(bump["server"])
    for (ok, name, old, new), servers in results.items():
        if ok:
            print(clifmt.GREEN + f"✅ Bumped {name} {old} → {new} on {label(env, servers)}")
        else:
            print(clifmt.FAIL + f"❌ {name} on {label(env, servers)} isn't on its new .jar ({new}) - check its plugins folder")


def confirm(args, question):
    """Ask whether to go ahead, stopping SlabCLI unless the answer is y - with a warning first for Production, which
    normally only changes through a push of a tested Staging."""
    if args.target == "production":
        print(clifmt.BOLD + "This changes the live Production servers - normally you'd bump Staging, test it, then push it")
    if input(clifmt.WHITE + f"{question} (y/N) ") != "y":
        abort_cli(args.subcommand)

def offer_restart(env, servers):
    """Ask whether to restart the {name: uuid} servers that were bumped, so they load their new .jars - and restart
    them if so."""
    if servers and input(clifmt.WHITE + f"Would you like to restart {label(env, servers)}? (y/N) ") == "y":
        ptero.power(env, servers, "restart")
