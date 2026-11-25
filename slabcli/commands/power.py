from slabcli import config
from slabcli.common.cli import Abort, clifmt
from slabcli.core import ptero

STATE_COLORS = {"running": clifmt.GREEN, "offline": clifmt.RED}  # any other state is shown in yellow


def run(args):
    """Send args.signal ('start', 'stop' or 'restart') to every server in the target environment, then wait for them
    all to finish acting on it."""
    servers = get_servers(args.target)
    print(clifmt.WHITE + f"Sending {args.signal} to the {args.target.capitalize()} servers: {', '.join(servers)}")
    if not ptero.power(args.target, servers, args.signal):
        raise Abort("Check the servers in the panel")


def status(args):
    """Print the state of every server in the target environment - or in both environments, if none is given."""
    for env in [args.target] if args.target else ["production", "staging"]:
        print(clifmt.BOLD + env.capitalize() + clifmt.END)
        for name, server_id in get_servers(env).items():
            state = ptero.get_state(server_id)
            print(f"  {ptero.LABELS[env] + name:<18}{STATE_COLORS.get(state, clifmt.YELLOW)}{state}{clifmt.END}")


def get_servers(env):
    """Return the {name: uuid} servers that config.yml lists for an environment, e.g. "staging"."""
    servers = (config.load_config().get("servers") or {}).get(env)
    if not servers:
        raise Abort(f"config.yml lists no servers under servers.{env}")
    return servers
