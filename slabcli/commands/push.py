import time as t
from slabcli import config
from slabcli.core import ptero, sync
from slabcli.common.cli import clifmt, abort_cli
from datetime import datetime, timezone

def add_arguments(parser):
    """Add the options for `slabcli push`."""
    parser.add_argument('--update-only', '-u', action='store_true', help='push the config changes only, with no copying of files at all')
    parser.add_argument('--dry-run', '-y', action='store_true', help='skip prompts, and only show which changes would be pushed to Production. Useful for writing to log files.')
    parser.add_argument('--verbose', '-v', action='store_true', help='show the config values being replaced, which are hidden by default as they include passwords and tokens')

def run(args):
    """Push Staging to Production: show what's about to happen, check it's wanted, then sync."""
    cfg = config.load_config()
    args.direction = sync.PUSH

    print_cmd_info(args,cfg)

    if not args.dry_run:
        y = input("Are you sure you wish to continue? (y/N) ")
        if y != "y":
            abort_cli(args.subcommand)
        if not args.dry_run:
            print(clifmt.WARNING + "Please ensure the SMP servers are powered off prior to running any push operation, to avoid any potential errors")
            print(clifmt.WARNING + "(Running the " + clifmt.WHITE + "/stop server:SMPtNetwork" + clifmt.WARNING + " modbot command in our Discord is typically the fastest way)")
            print('')
            
            y = input(clifmt.WHITE + "Are the Proxy/Survival/Resource/Passage SMP servers powered off? (y/N) ")
            if y != "y":
                abort_cli(args.subcommand)

    if not args.update_only:
        match_java_images(args, cfg)
    sync.run(args, cfg)

def match_java_images(args, cfg):
    """Offer to switch each Production server to its Staging server's Docker image where they differ, as `slabcli bump
    servers` may have moved Staging to a newer Java - which the server .jars being pushed will need."""
    for name, staging_id in cfg["servers"].get("staging", {}).items():
        production_id = cfg["servers"].get("production", {}).get(name)
        staging_image = ptero.get_image(staging_id)
        production_image = ptero.get_image(production_id) if production_id else None
        if staging_image and production_image and staging_image != production_image:
            print(clifmt.WARNING + f"SMP {name} runs {production_image}, but test-{name} runs {staging_image}")
            if not args.dry_run and input(clifmt.WHITE + f"Switch SMP {name} to {staging_image}? (y/N) ") == "y":
                ptero.set_image(production_id, staging_image)

def print_cmd_info(args, cfg):
    """Print when Production was last pushed to and what a push will do, then (unless it's a dry run) pause for 11
    seconds, in case the push was run by accident."""
    last_push_files = cfg.get("meta", {}).get("last_push_files")
    last_push_config_only = cfg.get("meta", {}).get("last_push_cfg")

    if last_push_files:
        ts_local = datetime.fromtimestamp(last_push_files, tz=timezone.utc)
        ts_readable = ts_local.strftime("%Y-%m-%d %H:%M:%S UTC")
        print(clifmt.OKGREEN + f"Last update of all files/folders from Staging to Production occurred at: {ts_readable}")
    if last_push_config_only:
        ts_local = datetime.fromtimestamp(last_push_config_only, tz=timezone.utc)
        ts_readable = ts_local.strftime("%Y-%m-%d %H:%M:%S UTC")
        print(clifmt.OKCYAN + f"Last update of Production config files from SlabCLI's config.yml occurred at: {ts_readable}")
    print('')

    print(clifmt.WARNING + 'This will stop the Production servers, push files and folders defined in config.yml from Staging to Production, and update files with values defined in SlabCLI\'s config.yml')
    print(clifmt.BOLD + 'Please ensure Staging has been tested, Production has very recent backups, & lockdown is set in the Bouncer/persistent.yml if required.')

    if not args.dry_run:
        print('This is a very dangerous command to run accidentally - pausing for 11s to be very certain that this is what you want!')
        t.sleep(11)