import argparse
from slabcli.commands import bump, power, push, pull
from slabcli.common.cli import Abort, abort_cli, clifmt

def main():
    """Run SlabCLI: read the subcommand and options it was given, then run that subcommand."""
    # Create the parser
    parser = argparse.ArgumentParser(
        prog='slabcli',
        description='Slabserver CLI for managing server state',
    )

    add_subcommands(parser)
    args = parser.parse_args()

    print(clifmt.HEADER + f'\nSlabCLI | {args.subcommand}\n')

    try:
        args.func(args)
    except Abort as e:
        print(clifmt.FAIL + str(e))
        abort_cli(args.subcommand)

def add_subcommands(parser: argparse.ArgumentParser):
    """Set up the push, pull, bump, stop, start, restart and status subcommands, each with its options and the function that runs it."""
    subparsers = parser.add_subparsers(title='subcommands', dest='subcommand', required=True)

    # Push subcommand
    push_parser = subparsers.add_parser('push', help='Push state of Staging to Production')
    push.add_arguments(push_parser)
    push_parser.set_defaults(func=push.run)

    # Pull subcommand
    pull_parser = subparsers.add_parser('pull', help='Pull state of Production to Staging')
    pull.add_arguments(pull_parser)
    pull_parser.set_defaults(func=pull.run)

    # Bump subcommand
    bump_parser = subparsers.add_parser('bump', help='Update the Paper/BungeeCord server .jars or plugins of Staging or Production')
    bump.add_arguments(bump_parser)
    bump_parser.set_defaults(func=bump.run)

    # Stop subcommand
    stop_parser = subparsers.add_parser('stop', help='Stop Staging or Production servers')
    stop_parser.add_argument("target", choices=["production", "staging"], help="Servers to stop")
    stop_parser.set_defaults(func=power.run, signal="stop")

    # Start subcommand
    start_parser = subparsers.add_parser('start', help='Start Staging or Production servers')
    start_parser.add_argument("target", choices=["production", "staging"], help="Servers to start")
    start_parser.set_defaults(func=power.run, signal="start")

    # Restart subcommand
    restart_parser = subparsers.add_parser('restart', help='Restart Staging or Production servers')
    restart_parser.add_argument("target", choices=["production", "staging"], help="Servers to restart")
    restart_parser.set_defaults(func=power.run, signal="restart")

    # Status subcommand
    status_parser = subparsers.add_parser('status', help='Show whether Staging and Production servers are running')
    status_parser.add_argument("target", choices=["production", "staging"], nargs="?", help="Only show these servers")
    status_parser.set_defaults(func=power.status)

# This goes last, so that add_subcommands exists by the time `python -m slabcli` runs main()
if __name__ == '__main__':
    main()

