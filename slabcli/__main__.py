import argparse
import sys

from slabcli import __version__, config
from slabcli.commands import power, pull, push
from slabcli.common import cli

EXAMPLES = """examples:
  slabcli pull --dry-run > pull.log   preview a pull, saving the output to a file
  slabcli push                        push Staging to Production (asks before changing anything)
  slabcli status                      show which servers are running
  slabcli restart staging             restart every Staging server
"""


def main(argv=None):
    parser = argparse.ArgumentParser(prog="slabcli", description="Slabserver CLI for managing server state",
                                     epilog=EXAMPLES, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    add_subcommands(parser)
    args = parser.parse_args(argv)

    title = " ".join(filter(None, (args.subcommand, getattr(args, "target", None))))
    if getattr(args, "dry_run", False):
        title += " [DRY RUN]"
    cli.out(f"\nSlabCLI | {title}\n", cli.BOLD, cli.MAGENTA)
    try:
        args.func(args)
    except cli.Abort as e:
        cli.error(str(e))
        sys.exit(1)
    except KeyboardInterrupt:
        cli.error("\nInterrupted")
        sys.exit(130)


def add_subcommands(parser):
    subparsers = parser.add_subparsers(title="subcommands", dest="subcommand", required=True)

    for name, command, summary in (("push", push, "Push state of Staging to Production"),
                                   ("pull", pull, "Pull state of Production to Staging")):
        subparser = subparsers.add_parser(name, help=summary, description=summary)
        command.add_arguments(subparser)
        subparser.set_defaults(func=command.run)

    for signal in ("start", "stop", "restart"):
        summary = f"{signal.capitalize()} Staging or Production servers"
        subparser = subparsers.add_parser(signal, help=summary, description=summary)
        subparser.add_argument("target", choices=config.ENVIRONMENTS, help=f"servers to {signal}")
        subparser.set_defaults(func=power.run, signal=signal)

    summary = "Show whether each server is running"
    subparser = subparsers.add_parser("status", help=summary, description=summary)
    subparser.add_argument("target", choices=config.ENVIRONMENTS, nargs="?", help="only show these servers")
    subparser.set_defaults(func=power.status)


if __name__ == "__main__":
    main()
