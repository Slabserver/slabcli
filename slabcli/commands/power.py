import argparse
from slabcli import config
from slabcli.core.ptero import stop_servers, start_servers, restart_servers

def add_arguments(parser: argparse.ArgumentParser) -> None:
    """Add options for the stop, start and restart subcommands - they have none yet, besides their target."""
    pass

def stop(args):
    """Stop every server in the target environment (production or staging)."""
    return stop_servers(get_servers(args.target))

def start(args):
    """Start every server in the target environment (production or staging)."""
    return start_servers(get_servers(args.target))

def restart(args):
    """Restart every server in the target environment (production or staging)."""
    return restart_servers(get_servers(args.target))

def get_servers(server_type):
    """Return the {name: uuid} servers that config.yml lists for an environment, e.g. "staging"."""
    cfg = config.load_config()
    return cfg["servers"].get(server_type, {})