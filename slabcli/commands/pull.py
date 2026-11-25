"""pull: reset Staging to a copy of Production."""
import filecmp
import os

from slabcli import config
from slabcli.common import cli
from slabcli.core import ptero, sync

JARS = {"proxy": "bungeecord.jar"}  # each server's jar, where it isn't server.jar


def add_arguments(parser):
    parser.add_argument("-u", "--update-only", action="store_true",
                        help="only update Staging's config files with values from config.yml - no servers are "
                             "stopped and no files are copied")
    parser.add_argument("-f", "--force-reset", action="store_true",
                        help="pull even if Staging and Production run different server jars (e.g. mid-upgrade)")
    sync.add_arguments(parser)


def run(args):
    cfg = config.load()
    job = sync.Sync(sync.PULL, cfg, args)
    sync.print_last_synced(cfg, sync.PULL)
    job.describe()

    if args.update_only:
        cli.warn("This will only update Staging's config files with values from config.yml, as --update-only is set")
        cli.out("Are you certain that Staging has all required config files from Production?", cli.BOLD)
    else:
        cli.warn("This will stop the Staging servers, replace their files with Production's, and update config "
                 "files with values from config.yml")
        cli.out("Please ensure you are ready for any Staging changes to be reset by Production", cli.BOLD)
        check_jars(job, args)
    cli.out()

    if not args.dry_run and not cli.confirm("Are you sure you wish to continue?"):
        raise cli.Abort("Aborted - nothing was changed")
    job.run()


def check_jars(job, args):
    """Refuse to pull over a Staging whose server jars differ from Production's, as it's likely mid-upgrade."""
    problems = []
    for name, prod_id, staging_id in job.servers:
        jar = JARS.get(name, "server.jar")
        prod_jar, staging_jar = (os.path.join(ptero.server_dir(i), jar) for i in (prod_id, staging_id))
        missing = [config.label(env, name) for env, path in (("production", prod_jar), ("staging", staging_jar))
                   if not os.path.isfile(path)]
        if missing:
            problems.append(f"{' and '.join(missing)} {'has' if len(missing) == 1 else 'have'} no {jar}")
        elif not filecmp.cmp(prod_jar, staging_jar, shallow=False):
            problems.append(f"SMP {name} and test-{name} run different {jar} files")
    if not problems:
        return

    cli.error("Staging and Production aren't running the same server jars - Staging is likely being upgraded to a "
              "newer Minecraft version:\n  " + "\n  ".join(problems))
    cli.error("A pull should follow a successful push - unless Staging is being reset, you are likely to override "
              "a Staging upgrade by mistake")
    if args.force_reset:
        cli.warn("Continuing anyway, as --force-reset is set")
    elif args.dry_run:
        cli.warn("A real pull would stop here, unless run with --force-reset")
    else:
        raise cli.Abort("If you are certain this is what you want, run 'slabcli pull --force-reset' to bypass "
                        "this check")
