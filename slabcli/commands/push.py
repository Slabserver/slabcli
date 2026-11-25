"""push: copy Staging's tested changes to Production."""
from slabcli import config
from slabcli.common import cli
from slabcli.core import sync

PAUSE = 11  # seconds to wait before a real push, in case it was run by accident


def add_arguments(parser):
    parser.add_argument("-u", "--update-only", action="store_true",
                        help="only update Production's config files with values from config.yml - no servers are "
                             "stopped and no files are copied")
    sync.add_arguments(parser)


def run(args):
    cfg = config.load()
    job = sync.Sync(sync.PUSH, cfg, args)
    sync.print_last_synced(cfg, sync.PUSH)
    job.describe()

    if args.update_only:
        cli.warn("This will only update Production's config files with values from config.yml, as --update-only is set")
    else:
        cli.warn("This will stop the Production servers, push the files and folders allowed by config.yml from "
                 "Staging to Production, and update config files with values from config.yml")
    cli.out("Please ensure Staging has been tested, Production has very recent backups, & lockdown is set in the "
            "Bouncer/persistent.yml if required.", cli.BOLD)
    cli.out()
    if args.dry_run:
        return job.run()

    cli.countdown(PAUSE, "This is a very dangerous command to run accidentally - pausing to be certain it's what "
                         "you want")
    if not cli.confirm("Are you sure you wish to continue?"):
        raise cli.Abort("Aborted - nothing was changed")
    cli.warn("Please ensure the SMP servers are powered off before any push, to avoid any potential errors")
    cli.warn("(Running the /stop server:SMPtNetwork modbot command in our Discord is typically the fastest way)")
    servers = "/".join(name.capitalize() for name, _, _ in job.servers)
    if not cli.confirm(f"Are the {servers} SMP servers powered off?"):
        raise cli.Abort("Aborted - nothing was changed")
    job.run()
