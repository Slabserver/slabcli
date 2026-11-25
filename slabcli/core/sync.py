"""Push or pull server files and config values between Staging and Production.

push: Staging -> Production, replacing only the files and folders that config.yml allows
pull: Production -> Staging, resetting each Staging server to a copy of its Production server
"""
import argparse
import os
import re
import shutil
import time
from datetime import datetime, timezone

from slabcli import config
from slabcli.common import cli
from slabcli.core import ptero

PUSH, PULL = "push", "pull"
DIRECTIONS = {PUSH: ("staging", "production"), PULL: ("production", "staging")}  # (source, destination)
CONFIG_EXTENSIONS = (".conf", ".txt", ".properties", ".yml", ".yaml")
TEXT = {"encoding": "utf-8", "errors": "surrogateescape", "newline": ""}  # keep config files' bytes as they were
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.IGNORECASE)

# Staging's database port 3307 maps to Production's 3306 - *except* for CoreProtect/MineProtect, which use 3308 in
# Production. This breaks the "Prod is Staging" philosophy and makes Marine very sad; fix the ports and delete this.
COREPROTECT_DIRS = ("/plugins/CoreProtect", "/plugins/MineProtect")
COREPROTECT_PORTS = {PUSH: {"3306": "3308", "3307": "3308"}, PULL: {"3306": "3307", "3308": "3307"}}


def add_arguments(parser):
    """Options shared by push and pull."""
    parser.add_argument("-n", "--dry-run", action="store_true",
                        help="only show what would change, with no prompts - handy for saving to a log file")
    parser.add_argument("-y", dest="dry_run", action="store_true", help=argparse.SUPPRESS)  # -n's old name
    parser.add_argument("-v", "--verbose", action="store_true", help="also show the config values being replaced")


def print_last_synced(cfg, direction):
    """When this direction last ran, in full and including --update-only runs."""
    meta = cfg.get("meta") or {}
    for title, key in ((f"Last {direction}", "cfg"), (f"Last full {direction}", "files")):
        timestamp = meta.get(f"last_{direction}_{key}")
        cli.out(f"{title + ':':<16}{describe_time(timestamp) if timestamp else 'never'}")
    cli.out()


def describe_time(timestamp):
    """e.g. '2026-11-20 14:03:11 UTC (5 days ago)'"""
    when = datetime.fromtimestamp(timestamp, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    seconds = time.time() - timestamp
    for unit, size in (("day", 86400), ("hour", 3600), ("minute", 60)):
        if seconds >= size:
            count = int(seconds // size)
            return f"{when} ({count} {unit}{'s' if count != 1 else ''} ago)"
    return f"{when} (just now)"


def value_pattern(values):
    """A regex matching any of values, so they can all be swapped in one pass - and a swapped-in value is never
    swapped again. Longer values are matched first, so '172.18.0.1:40000' wins over '172.18.0.1', and a value is
    never matched inside a longer number, so port '7000' leaves '17000', '70001' and '-7000.5' alone."""
    parts = []
    for value in sorted(values, key=len, reverse=True):
        part = re.escape(value)
        if value[0] in "0123456789":
            part = r"(?<![0-9])(?<![0-9]\.)" + part
        if value[-1] in "0123456789":
            part += r"(?!\.?[0-9])"
        parts.append(part)
    return re.compile("|".join(parts))


class Sync:
    """A push or pull, checked against config.yml before anything is touched."""

    def __init__(self, direction, cfg, args):
        self.direction, self.cfg = direction, cfg
        self.dry_run, self.update_only, self.verbose = args.dry_run, args.update_only, args.verbose
        self.source, self.dest = DIRECTIONS[direction]
        self.servers = self.check_servers()
        self.values = config.value_swaps(cfg, self.source, self.dest)
        if not self.values:
            raise cli.Abort(f"replacements.{self.source} and replacements.{self.dest} in config.yml have no "
                            "differing values, so there'd be nothing to swap")
        self.pattern = value_pattern(self.values)
        self.ports = COREPROTECT_PORTS[direction]
        self.port_pattern = value_pattern(self.ports)
        self.exempt = config.path_list(cfg, f"exempt_{direction}_paths")
        self.allowed_paths = config.path_list(cfg, "allowed_push_paths")
        self.allowed_files = config.path_list(cfg, "allowed_push_files")
        self.allowed_filetypes = tuple(t.lower() for t in config.path_list(cfg, "allowed_push_filetypes"))

    def check_servers(self):
        """[(name, source_uuid, dest_uuid)] - once it's certain syncing them can only touch their own folders."""
        source, dest = config.servers(self.cfg, self.source), config.servers(self.cfg, self.dest)
        if source.keys() != dest.keys():
            raise cli.Abort(f"servers.{self.source} and servers.{self.dest} in config.yml must list the same servers")
        ids = [*source.values(), *dest.values()]
        for server_id in ids:
            if not isinstance(server_id, str) or not UUID.fullmatch(server_id):
                raise cli.Abort(f"{server_id!r} under servers in config.yml isn't a server UUID")
            if not os.path.isdir(ptero.server_dir(server_id)):
                raise cli.Abort(f"No server folder found at {ptero.server_dir(server_id)}")
        if len({i.lower() for i in ids}) != len(ids):
            raise cli.Abort("Every server under servers in config.yml needs its own UUID")
        return [(name, source[name], dest[name]) for name in source]

    def describe(self):
        """Print what this sync will act on, so it can be checked before confirming."""
        cli.out(f"{self.source.capitalize()} → {self.dest.capitalize()}:", cli.BOLD)
        width = max(len(name) for name, _, _ in self.servers)
        for name, src, dst in self.servers:
            cli.out(f"  {name:<{width}}  {src[:8]} → {dst[:8]}")
        options = [("Exempt paths", self.exempt)]
        if self.direction == PUSH and not self.update_only:
            options += [("Allowed paths", self.allowed_paths), ("Allowed files", self.allowed_files),
                        ("Allowed filetypes", self.allowed_filetypes)]
        for title, values in options:
            cli.out(f"{title + ':':<19}{', '.join(values) or '-'}")
        hint = "" if self.verbose else " (use -v to list them)"
        cli.out(f"Replacing {len(self.values)} config values{hint}")
        if self.verbose:
            for old, new in self.values.items():
                cli.out(f"  {old} → {new}", cli.GRAY)
        cli.out()

    def run(self):
        """Stop the destination servers, sync each one's files and config values, then offer to start them again."""
        dest = self.dest.capitalize()
        dest_servers = {name: dst for name, _, dst in self.servers}
        if not self.update_only:
            self.log(f"Stopping the {dest} servers")
            if not self.dry_run and not ptero.power(self.dest, dest_servers, "stop"):
                raise cli.Abort(f"No files were changed, as the {dest} servers didn't all stop")

        # A dry run doesn't copy anything, so it can only check config files when no files are being synced
        check_config = self.update_only or not self.dry_run
        updated = 0
        for name, src_id, dst_id in self.servers:
            src_root, dst_root = ptero.server_dir(src_id), ptero.server_dir(dst_id)
            cli.heading(f"{config.label(self.source, name)} → {config.label(self.dest, name)}")
            if not self.update_only:
                sync_files = self.pull_files if self.direction == PULL else self.push_files
                sync_files(src_root, dst_root)
            if check_config:
                updated += self.update_config_files(dst_root)
        cli.out()
        if check_config:
            self.log(f"Updated {updated} config file{'s' if updated != 1 else ''}", cli.GREEN)
        else:
            self.log("Config values would then be updated - a dry run can't list which files, as it hasn't copied "
                     "any", cli.GREEN)
        if self.dry_run:
            return

        self.record_sync()
        verb = "restart" if self.update_only else "start"  # a full sync leaves the servers stopped
        if cli.confirm(f"Would you like to {verb} the {dest} servers?"):
            if not ptero.power(self.dest, dest_servers, verb):
                raise cli.Abort(f"The {dest} servers didn't all come back up - check them in the panel")

    def pull_files(self, src_root, dst_root):
        """Reset a Staging server's folder to a copy of its Production server's, minus exempt paths."""
        self.log("Deleting everything in its folder:")
        print_contents(dst_root)
        if not self.dry_run:
            for name in os.listdir(dst_root):
                try:
                    remove(os.path.join(dst_root, name))
                except OSError as e:
                    cli.warn(f"  Couldn't delete {name}: {e}")

        # Not shutil.ignore_patterns, as it only matches names - missing exempt paths like Plan/serverConfiguration
        def ignore(folder, names):
            return {name for name in names
                    if contains_any(self.exempt, os.path.relpath(os.path.join(folder, name), src_root))}

        self.log("Copying in Production's folder:")
        print_contents(src_root, ignore)
        if not self.dry_run:
            shutil.copytree(src_root, dst_root, dirs_exist_ok=True, ignore=ignore)

        # Use Staging's own server icon, to tell the servers apart in Minecraft's server list
        icon = os.path.join(src_root, "server-icon-staging.png")
        if os.path.exists(icon):
            self.log("Replacing server-icon.png with server-icon-staging.png")
            if not self.dry_run:
                shutil.copy2(icon, os.path.join(dst_root, "server-icon.png"))

    def push_files(self, src_root, dst_root):
        """Replace the allowed files and folders in a Production server's folder with Staging's."""
        # Delete what's being replaced first - including all plugin jars, so removed or renamed plugins don't linger
        for root, dirs, files in os.walk(dst_root):
            dirs.sort()
            for d in list(dirs):
                path = os.path.join(root, d)
                if contains_any(self.allowed_paths, os.path.relpath(path, dst_root)):
                    dirs.remove(d)  # deleted whole, so don't look inside
                    self.delete(path, dst_root)
            for f in sorted(files):
                path = os.path.join(root, f)
                plugin_jar = os.path.basename(root) == "plugins" and f.lower().endswith((".jar", ".old"))
                if plugin_jar or contains_any(self.allowed_files, os.path.relpath(path, dst_root)):
                    self.delete(path, dst_root)

        for root, dirs, files in os.walk(src_root):
            dirs.sort()
            for f in sorted(files):
                src = os.path.join(root, f)
                rel = os.path.relpath(src, src_root)
                if self.should_push(rel):
                    self.log(f"Copying {rel}")
                    if not self.dry_run:
                        dst = os.path.join(dst_root, rel)
                        os.makedirs(os.path.dirname(dst), exist_ok=True)
                        shutil.copy2(src, dst)

    def should_push(self, rel):
        """Whether a file may be pushed, by its path inside the server folder: it's under an allowed path, or an
        allowed file or filetype - and not exempt."""
        allowed = (contains_any(self.allowed_paths, rel) or contains_any(self.allowed_files, rel)
                   or rel.lower().endswith(self.allowed_filetypes))
        return allowed and not contains_any(self.exempt, rel)

    def delete(self, path, root):
        is_dir = os.path.isdir(path) and not os.path.islink(path)
        self.log(f"Deleting {os.path.relpath(path, root)}{'/' if is_dir else ''}")
        if not self.dry_run:
            try:
                remove(path)
            except OSError as e:
                cli.warn(f"  Couldn't delete it: {e}")

    def update_config_files(self, dst_root):
        """Swap source values for destination values in a server's config files. Returns how many changed."""
        updated = 0
        for path in config_files(dst_root):
            with open(path, **TEXT) as f:
                content = f.read()
            found = {old: self.values[old] for old in self.pattern.findall(content)}
            new = self.pattern.sub(lambda m: self.values[m.group()], content)
            if contains_any(COREPROTECT_DIRS, path):
                found.update({old: self.ports[old] for old in self.port_pattern.findall(new)})
                new = self.port_pattern.sub(lambda m: self.ports[m.group()], new)
            if new == content:
                continue

            rel = os.path.relpath(path, dst_root)
            if contains_any(self.exempt, rel):
                self.log(f"Skipping {rel}, as it matches an exempt path", cli.GRAY)
                continue
            if self.verbose:
                changes = ", ".join(f"{old} → {value}" for old, value in found.items())
            else:
                changes = f"{len(found)} value{'s' if len(found) != 1 else ''}"
            self.log(f"Updating {rel} ({changes})")
            if not self.dry_run:
                with open(path, "w", **TEXT) as f:
                    f.write(new)
            updated += 1
        return updated

    def record_sync(self):
        """Save the time of this sync to config.yml, for the next run's 'Last push/pull' info."""
        meta = self.cfg.get("meta") or {}
        now = int(time.time())
        meta[f"last_{self.direction}_cfg"] = now
        if not self.update_only:
            meta[f"last_{self.direction}_files"] = now
        self.cfg["meta"] = meta
        config.save(self.cfg)
        cli.out(f"Saved the time of this {self.direction} to config.yml", cli.GRAY)

    def log(self, text, *codes):
        """Print an action, marked as hypothetical in a dry run."""
        prefix = cli.style("[DRY RUN] ", cli.YELLOW) if self.dry_run else ""
        print(prefix + cli.style(text, *codes))


def contains_any(substrings, text):
    return any(s in text for s in substrings)


def remove(path):
    """Delete a file, symlink or folder."""
    if os.path.isdir(path) and not os.path.islink(path):
        shutil.rmtree(path)
    else:
        os.remove(path)


def config_files(root):
    """The config files under root, in a stable order."""
    for dirpath, dirs, files in os.walk(root):
        dirs.sort()
        for f in sorted(files):
            if f.endswith(CONFIG_EXTENSIONS):
                yield os.path.join(dirpath, f)


def print_contents(root, ignore=None):
    """List a folder's top-level contents, minus anything `ignore` would skip."""
    names = sorted(os.listdir(root))
    skipped = ignore(root, names) if ignore else set()
    for name in names:
        if name not in skipped:
            cli.out(f"  {name}{'/' if os.path.isdir(os.path.join(root, name)) else ''}", cli.GRAY)
