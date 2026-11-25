"""Pterodactyl: where server files live, and the client API for power signals and server state."""
import os
import time

import requests

from slabcli import config
from slabcli.common import cli

DATA_ROOT = "/srv/daemon-data/"  # Wings keeps each server's files in a folder named after its UUID
POLL_INTERVAL = 5  # seconds between state checks
POLL_TIMEOUT = 150  # seconds to wait for servers to reach a state
SIGNAL_STATES = {"start": "running", "restart": "running", "stop": "offline"}  # where each signal should end up


def server_dir(server_id):
    return os.path.join(DATA_ROOT, server_id)


def request(method, server_id, endpoint, **kwargs):
    """Call the client API for one server, e.g. request("GET", uuid, "resources")."""
    ptero = config.load().get("pterodactyl") or {}
    if not ptero.get("api_url") or not ptero.get("api_token"):
        raise cli.Abort("config.yml needs pterodactyl.api_url and pterodactyl.api_token to talk to the panel")
    short_id = server_id.split("-")[0]  # the client API knows servers by the first block of their UUID
    try:
        response = requests.request(
            method,
            f"{ptero['api_url'].rstrip('/')}/{short_id}/{endpoint}",
            headers={
                "Authorization": f"Bearer {ptero['api_token']}",
                "Accept": "Application/vnd.pterodactyl.v1+json",
                "Content-Type": "application/json",
            },
            timeout=10,
            **kwargs,
        )
        response.raise_for_status()
    except requests.RequestException as e:
        raise cli.Abort(f"Pterodactyl API request failed: {e}")
    return response


def get_state(server_id):
    """'offline', 'starting', 'running' or 'stopping'."""
    return request("GET", server_id, "resources").json()["attributes"]["current_state"]


def power(env, servers, signal):
    """Send a power signal to an environment's {name: uuid} servers, then wait for them all to finish acting on it."""
    for server_id in servers.values():
        request("POST", server_id, "power", json={"signal": signal})
    return wait_for(env, servers, SIGNAL_STATES[signal])


def wait_for(env, servers, state):
    """Poll until every server is in `state`, printing each change. Returns False if that takes over POLL_TIMEOUT."""
    pending, seen = dict(servers), {}
    deadline = time.monotonic() + POLL_TIMEOUT
    while pending:
        if time.monotonic() > deadline:
            stuck = ", ".join(f"{config.label(env, name)} ({seen.get(name)})" for name in pending)
            cli.error(f"❌ Timed out after {POLL_TIMEOUT}s waiting for {stuck} to be {state}")
            return False
        time.sleep(POLL_INTERVAL)  # checking straight after a signal could catch a server before it changes state
        for name, server_id in list(pending.items()):
            current = get_state(server_id)
            if current != seen.get(name):
                cli.out(f"  {config.label(env, name)}: {current}", cli.GRAY)
                seen[name] = current
            if current == state:
                del pending[name]
    cli.out(f"✅ All {env.capitalize()} servers are {state}", cli.GREEN)
    return True
