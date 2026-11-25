"""start / stop / restart / status: control or check an environment's servers."""
from slabcli import config
from slabcli.common import cli
from slabcli.core import ptero

STATE_COLORS = {"running": cli.GREEN, "offline": cli.RED}


def run(args):
    servers = config.servers(config.load(), args.target)
    cli.out(f"Sending {args.signal} to the {args.target.capitalize()} servers: {', '.join(servers)}")
    if not ptero.power(args.target, servers, args.signal):
        raise cli.Abort("Check the servers in the panel")


def status(args):
    cfg = config.load()
    for env in [args.target] if args.target else config.ENVIRONMENTS:
        cli.out(env.capitalize(), cli.BOLD)
        for name, server_id in config.servers(cfg, env).items():
            state = ptero.get_state(server_id)
            cli.out(f"  {config.label(env, name):<18}{cli.style(state, STATE_COLORS.get(state, cli.YELLOW))}")
