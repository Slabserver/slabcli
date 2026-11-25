import os
import re
import time
import shutil
from slabcli import config
from slabcli.common.cli import Abort, clifmt
from slabcli.core import ptero
from slabcli.common.utils import file_has_extension, print_directory_contents, substring_in_string

clicolor = clifmt.GREEN
print_prefix = ""
should_sync = True

PUSH = "push"
PULL = "pull"

PTERO_ROOT = "/srv/daemon-data/"
SERVER_TYPE = {PUSH: "SMP ", PULL: "test-"}
SERVER_DIRECTIONS = {PUSH: ("staging", "production"), PULL: ("production", "staging")}
SERVER_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")  # each server folder's name

# CoreProtect / MineProtect config files get their database port swapped too, to handle an unfortunate port issue we
# created: the Staging port '3307' maps to '3306' in Production *except* for Coreprotect/Mineprotect, which uses '3308'.
# This should be fixed in the future, and makes Marine very sad for it breaking the "Prod is Staging" philosophy.
#TODO: remove this horrible edge case for CoreProtect/MineProtect in the future
COREPROTECT_PORTS = {PUSH: {"3306": "3308", "3307": "3308"}, PULL: {"3306": "3307", "3308": "3307"}}

def run(args, cfg):
    """Syncs Staging <-> Production servers depending on direction.

    This function performs two main steps:
    1. Sync files from source to destination servers based on the given direction (PUSH or PULL).
    2. Apply config replacements from config.yml to ensure servers are set up correctly post-sync.
    """

    # Determine source and destination servers and their replacement mappings,
    # based on sync direction (PUSH = staging → production, PULL = production → staging).
    source, dest = SERVER_DIRECTIONS[args.direction]

    # Build list of paths to exclude from processing (e.g. world files or user-specified paths)
    exempt_paths = config.get_path_list(cfg, "exempt_" + args.direction + "_paths")

    replacements, invalid_keys = config.compute_config_replacements(
        cfg["replacements"].get(source, {}),
        cfg["replacements"].get(dest, {})
    )
    # Validate that all necessary replacement keys are present and usable, and that there's something to replace
    if invalid_keys:
        raise Abort("Cannot update servers: fix the replacement keys in config.yml that are warned about above")
    if not replacements:
        raise Abort(f"Cannot update servers: replacements.{source} and replacements.{dest} in config.yml have no differing values")

    source_servers = cfg["servers"].get(source, {})
    dest_servers = cfg["servers"].get(dest, {})
    check_servers(source_servers, dest_servers)

    # Debug output to verify the setup before proceeding - the replacement values include passwords and tokens,
    # so they're only shown with --verbose
    if args.verbose:
        print(clifmt.LIGHT_GRAY + "replacements dict =", replacements)
    else:
        print(clifmt.LIGHT_GRAY + f"replacements dict = {len(replacements)} values (hidden, as they include passwords - use --verbose to show them)")
    print(clifmt.LIGHT_GRAY + "source_servers =", source_servers)
    print(clifmt.LIGHT_GRAY + "dest_servers =", dest_servers)
    print(clifmt.LIGHT_GRAY + "exempt paths =", exempt_paths)
    if args.direction == PUSH:
        # Reading these here also checks them before anything is stopped - sync_push reads them again for each server
        for key in ("allowed_push_paths", "allowed_push_files", "allowed_push_filetypes"):
            print(clifmt.LIGHT_GRAY + f"{key} =", config.get_path_list(cfg, key))

    if args.dry_run:
        global clicolor, print_prefix, should_sync
        clicolor = clifmt.YELLOW
        print_prefix = "[DRY RUN] "
        should_sync = False
        print(f"Running {args.direction} in {print_prefix}mode...")
        time.sleep(3)

    if not args.update_only:
        # Step 1: Stop destination servers via Pterodactyl API unless we're in update-only or dry-run mode,
        # and don't change any files unless they've all stopped
        if should_sync and not ptero.power(dest, dest_servers, "stop"):
            raise Abort(f"No files were changed, as the {dest.capitalize()} servers didn't all stop")

        # Step 2: Sync files from source to destination unless we're in update-only mode
        sync_server_files(args, cfg, source_servers, dest_servers, exempt_paths)

    # Step 3: Update server config files with any replacements, and CoreProtect / MineProtect's database port
    update_config_files(args, source_servers, dest_servers, replacements, exempt_paths)

    # Step 4: Log or persist the timestamp of this sync operation
    if should_sync:
        update_sync_timestamps(args, cfg)

    # Step 5: Optionally restart the servers
    if not args.dry_run:
        y = input(clifmt.WHITE + f"Would you like to restart the {dest.capitalize()} servers? (y/N) ")
        if y == "y":
            ptero.power(dest, dest_servers, "restart")

def check_servers(source_servers, dest_servers):
    """Make sure a sync can only touch its servers' own folders, before anything is stopped or changed.

    Both environments must list the same servers, each with its own server UUID and an existing folder. Otherwise, a
    missing or blank UUID would point the sync at /srv/daemon-data/ itself (which a pull would wipe), and a UUID
    copied into the wrong environment would sync a server with itself."""
    if source_servers.keys() != dest_servers.keys():
        raise Abort("Cannot sync: Production and Staging must list the same servers in config.yml")
    server_ids = list(source_servers.values()) + list(dest_servers.values())
    for server_id in server_ids:
        if not isinstance(server_id, str) or not SERVER_UUID.fullmatch(server_id):
            raise Abort(f"Cannot sync: {server_id!r} under servers in config.yml isn't a server UUID")
        if not os.path.isdir(PTERO_ROOT + server_id):
            raise Abort(f"Cannot sync: no server folder found at {PTERO_ROOT + server_id}")
    if len(set(server_ids)) != len(server_ids):
        raise Abort("Cannot sync: every server under servers in config.yml needs its own UUID")

def sync_server_files(args, cfg, source_servers, dest_servers, exempt_paths):
    """Dispatch sync by direction (PULL or PUSH)."""
    # check_servers has already made sure that each server has a folder in both environments
    for name in source_servers:
        source_server_root = PTERO_ROOT + source_servers[name]
        dest_server_root = PTERO_ROOT + dest_servers[name]

        if args.direction == PULL:
            sync_pull(args, cfg, name, source_server_root, dest_server_root, exempt_paths)
        elif args.direction == PUSH:
            sync_push(args, cfg, name, source_server_root, dest_server_root, exempt_paths)

def sync_pull(args, cfg, name, source_server_root, dest_server_root, exempt_pull_paths):
    """Sync an entire server directory from source to destination for PULL direction."""
    clear_directory_pull(args, dest_server_root, name)

    def ignore_exempt_paths(folder, names):
        """Return which of the names in folder not to copy: those whose path inside the server folder contains an
        exempt path. (shutil.ignore_patterns only checks names, so it missed exempt paths like Plan/serverConfiguration)"""
        return [item for item in names
                if substring_in_string(exempt_pull_paths, os.path.relpath(os.path.join(folder, item), source_server_root))]

    print(f"{print_prefix}Recursively copying SMP {name} directory to {SERVER_TYPE[args.direction]}{name}: "
          f"{source_server_root.removeprefix(PTERO_ROOT)} -> {dest_server_root.removeprefix(PTERO_ROOT)}")
    if should_sync:
        shutil.copytree(source_server_root, dest_server_root, dirs_exist_ok=True, ignore=ignore_exempt_paths)
    else:
        print_directory_contents(source_server_root, exempt_pull_paths)

    # Cosmetic change for Staging, substitute the server icon to differentiate them in Minecraft's server browser
    stage_icon = os.path.join(dest_server_root, "server-icon-staging.png")
    final_icon = os.path.join(dest_server_root, "server-icon.png")
    if os.path.exists(stage_icon):
        print(f"{print_prefix}Overwriting {final_icon.removeprefix(PTERO_ROOT)} with {stage_icon.removeprefix(PTERO_ROOT)}")
        if should_sync:
            shutil.copy2(stage_icon, final_icon)

def sync_push(args, cfg, name, source_server_root, dest_server_root, exempt_push_paths):
    """Sync selected files from source to destination for PUSH direction."""
    push_paths = config.get_path_list(cfg, "allowed_push_paths")
    push_files = config.get_path_list(cfg, "allowed_push_files")
    push_filetypes = config.get_path_list(cfg, "allowed_push_filetypes")

    clear_directory_push(args, name, dest_server_root, push_paths, push_files)

    for root, dirs, files in os.walk(source_server_root):
        for file in files:
            source_file = os.path.join(root, file)
            rel_file = os.path.relpath(source_file, source_server_root)  # its path inside the server folder
            dest_file = os.path.join(dest_server_root, rel_file)

            if should_push_file(rel_file, push_paths, push_filetypes, push_files, exempt_push_paths):
                print(f"{print_prefix}Copying {SERVER_TYPE[args.direction]}{name} {source_file.removeprefix(PTERO_ROOT)} -> {dest_file.removeprefix(PTERO_ROOT)}")
                if should_sync:
                    os.makedirs(os.path.dirname(dest_file), exist_ok=True)
                    shutil.copy2(source_file, dest_file)


def should_push_file(file, push_paths, push_filetypes, push_files, exempt_push_paths):
    """Return True if a file should be pushed: it's in an allowed folder, is an allowed file or has an allowed
    filetype - and isn't in an exempt folder.

    file is its path inside the server folder, e.g. plugins/Plan/config.yml - not its full path, as the folders above
    it could match too (an allowed path like "data" would match every file in /srv/daemon-data/)."""
    allowed = substring_in_string(push_paths, file) or substring_in_string(push_files, file) or file_has_extension(file, push_filetypes)
    return allowed and not substring_in_string(exempt_push_paths, file)
    
def clear_directory_pull(args, directory, name):
    """Remove all files/dirs inside `directory` when pulling (full wipe)."""
    
    rel_base = directory.removeprefix(PTERO_ROOT)

    print(f"{print_prefix}Deleting entire contents of {SERVER_TYPE[args.direction]}{name}: {rel_base}")
    print_directory_contents(directory, []) # show contents that will be deleted

    if should_sync:
        for item in os.listdir(directory):
            path = os.path.join(directory, item)
            if os.path.isfile(path) or os.path.islink(path):
                os.remove(path)
            elif os.path.isdir(path):
                shutil.rmtree(path)

def clear_directory_push(args, name, directory, push_paths, push_files):
    """Remove allowed files/dirs inside `directory` when pushing (selective delete), along with every .jar and .old
    file in a plugins folder, ready for Staging's plugins to be copied in. Like should_push_file, this matches each
    file and folder by its path inside `directory`."""

    print(f"{print_prefix}Checking files to delete for {SERVER_TYPE[args.direction]}{name}")

    for root, dirs, files in os.walk(directory, topdown=True):
        for dir in dirs:
            dir_path = os.path.join(root, dir)
            if substring_in_string(push_paths, os.path.relpath(dir_path, directory)):
                print(f"{print_prefix}Deleting dir: {dir_path.removeprefix(PTERO_ROOT)}")
                if should_sync:
                    try:
                        shutil.rmtree(dir_path)
                    except OSError:
                        print(f"Could not remove non-empty or locked dir: {dir_path.removeprefix(PTERO_ROOT)}")
        for file in files:
            path = os.path.join(root, file)
            is_plugins_folder = root.rstrip("/\\").endswith("/plugins")
            if substring_in_string(push_files, os.path.relpath(path, directory)) or (is_plugins_folder and file.lower().endswith((".jar", ".old"))):
                print(f"{print_prefix}Deleting file: {path.removeprefix(PTERO_ROOT)}")
                if should_sync:
                    os.remove(path)


def update_config_files(args, source_servers, dest_servers, replacements, exempt_paths):
    """Apply replacements to config files in destination folders - then CoreProtect/MineProtect's own database port
    swap (see COREPROTECT_PORTS) - printing how many files were updated.

    A dry run that isn't --update-only checks the source servers' files instead, as nothing has been copied yet."""

    print(clifmt.WHITE + f"{print_prefix}Updating config files...")
    print(clifmt.BROWN + f"{print_prefix}Including the Coreprotect/Mineprotect port edge case... please fix these ports in the future...")
    count = 0  # Track how many files were (or would be) updated

    servers_to_check = servers_to_log = dest_servers
    if args.dry_run and not args.update_only:
        servers_to_check = source_servers # in this case, the files wouldn't be copied yet, so check the source server

    # Loop over each server name in the destination server map
    for server_name in servers_to_check:
        check_server, log_server = servers_to_check[server_name], servers_to_log[server_name]
        print(clifmt.WHITE + f"{print_prefix}Checking {SERVER_TYPE[args.direction]}{server_name} server: " + PTERO_ROOT + log_server)

        # Walk through all directories and files within the server path
        for root, dirs, files in os.walk(PTERO_ROOT + check_server):
            for filename in files:
                if filename.endswith((".conf", ".txt", ".properties", ".yml", ".yaml")):
                    path = os.path.join(root, filename)
                    changed = process_config_file(args, path, replacements, exempt_paths, check_server, log_server)

                    # CoreProtect/MineProtect's database port then needs a swap of its own
                    if "/plugins/CoreProtect" in path or "/plugins/MineProtect" in path:
                        if process_config_file(args, path, COREPROTECT_PORTS[args.direction], exempt_paths, check_server, log_server):
                            changed = True

                    if changed:
                        count += 1

    # Summarize number of files updated or that would be updated
    f = "files" if count != 1 else "file" # Setup ternary vars for print
    print(f"{clicolor}{print_prefix}Updated " + f"{count} " + f)


def process_config_file(args, path, replacements, exempt_paths, check_server, log_server):
    """Apply replacements to a config file if changes are needed. Returns True if it was (or would be) changed.

    check_server is the UUID of the server folder the file is in, and log_server the one to name in its place in
    output - they only differ in a dry run, which checks the source server's files."""

    # Open the file at 'path' and read its entire content - as UTF-8, keeping its line endings and any other bytes
    # exactly as they were, so that only the replaced values change when it's written back
    with open(path, encoding="utf-8", errors="surrogateescape", newline="") as f:
        content = f.read()

    # Swap every value in one pass, so a value that has just been swapped in can't then be swapped again
    pattern = replacements_regex(replacements)
    found = pattern.findall(content)
    new_content = pattern.sub(lambda match: replacements[match.group()], content)
    if new_content == content:
        return False

    rel_path = os.path.relpath(path, PTERO_ROOT + check_server)  # the file's path inside its server folder
    print_path = os.path.join(log_server, rel_path)  # e.g. <server uuid>/plugins/Plan/config.yml
    if substring_in_string(exempt_paths, rel_path):
        print(clifmt.LIGHT_GRAY + f"{print_prefix}Skipping {print_path} as it contains an excluded directory or filetype")
        return False

    # The values include passwords and tokens, so without --verbose, only say how many changed
    changes = [key + " -> " + value for key, value in replacements.items() if key in found]
    shown_changes = ", ".join(changes) if args.verbose else len(changes)
    print(clicolor + f"{print_prefix}Writing new content to {print_path} (changes: {shown_changes})")
    if should_sync:
        with open(path, "w", encoding="utf-8", errors="surrogateescape", newline="") as f:
            f.write(new_content)
    return True


def replacements_regex(replacements):
    """Return a regex that finds any of the values to replace, so they can all be swapped in one pass.

    Longer values are tried first, so '172.18.0.1:40000' is swapped whole rather than as '172.18.0.1' plus the rest,
    and a value is never found inside a longer number, so port '7000' leaves '17000' and '70001' alone."""
    patterns = []
    for value in sorted(replacements, key=len, reverse=True):
        pattern = re.escape(value)
        if value[0] in "0123456789":
            pattern = r"(?<![0-9])(?<![0-9]\.)" + pattern  # not straight after a digit, or a digit and a '.'
        if value[-1] in "0123456789":
            pattern += r"(?!\.?[0-9])"  # not straight before a digit, or a '.' and a digit
        patterns.append(pattern)
    return re.compile("|".join(patterns))


def update_sync_timestamps(args, cfg):
    """Save timestamp info to our config file after a successful operation"""

    sync_time = int(time.time())
    cfg["meta"] = cfg.get("meta", {})

    # Update 'meta' array in config file with new timestamps
    cfg["meta"]["last_" + args.direction + "_cfg"] = sync_time
    if not args.update_only:
        cfg["meta"]["last_" + args.direction + "_files"] = sync_time
    print(
        f"Updating config.yml with last {args.direction} timestamp: {sync_time}"
    )

    # Update config file with new 'meta' values
    config.set_config(cfg)
