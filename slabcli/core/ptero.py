import time

import requests

from slabcli import config
from slabcli.common.cli import Abort, clifmt

POLL_INTERVAL = 5  # seconds between state checks
POLL_TIMEOUT = 150  # seconds to wait for servers to reach a state
SIGNAL_STATES = {"start": "running", "restart": "running", "stop": "offline"}  # where each signal should end up
LABELS = {"production": "SMP ", "staging": "test-"}  # how servers are named in output, e.g. 'SMP survival'


def request(method, server_id, endpoint, **kwargs):
    """Call the Pterodactyl client API for one server, e.g. request("GET", uuid, "resources"), and return its
    response. If the call fails, SlabCLI stops with the reason."""
    ptero = config.load_config().get("pterodactyl") or {}
    if not ptero.get("api_url") or not ptero.get("api_token"):
        raise Abort("config.yml needs pterodactyl.api_url and pterodactyl.api_token to talk to the panel")
    short_id = server_id.split("-")[0]  # the client API knows servers by the first block of their UUID
    try:
        response = requests.request(
            method,
            # an empty endpoint means the server itself, whose URL doesn't end in a '/'
            f"{ptero['api_url'].rstrip('/')}/{short_id}/{endpoint}".rstrip("/"),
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
        raise Abort(f"Pterodactyl API request failed: {e}")
    return response


def get_state(server_id):
    """Return a server's current state: 'offline', 'starting', 'running' or 'stopping'."""
    return request("GET", server_id, "resources").json()["attributes"]["current_state"]


def get_image(server_id):
    """Return the Docker image a server runs in, which decides its Java version, e.g.
    'ghcr.io/pterodactyl/yolks:java_21' - or None if the panel doesn't say."""
    return request("GET", server_id, "").json()["attributes"].get("docker_image")


def get_egg_images(server_id):
    """Return the Docker images a server's egg lets it switch between, as {label: image}, e.g.
    {"Java 25": "ghcr.io/pterodactyl/yolks:java_25"}."""
    return request("GET", server_id, "startup").json()["meta"].get("docker_images") or {}


def set_image(server_id, image):
    """Switch a server to another of its egg's Docker images, e.g. for a newer Java. It's used from the server's next
    start."""
    request("PUT", server_id, "settings/docker-image", json={"docker_image": image})


def power(env, servers, signal):
    """Send a power signal ('start', 'stop' or 'restart') to an environment's {name: uuid} servers, then wait for
    them all to finish acting on it. Returns False if they haven't within POLL_TIMEOUT seconds."""
    for server_id in servers.values():
        request("POST", server_id, "power", json={"signal": signal})
    return wait_for(env, servers, SIGNAL_STATES[signal])


def wait_for(env, servers, state):
    """Wait until all of an environment's {name: uuid} servers are in `state`, printing each change of state.
    Returns False, naming the servers that aren't there yet, if that takes longer than POLL_TIMEOUT seconds."""
    pending, seen = dict(servers), {}
    deadline = time.monotonic() + POLL_TIMEOUT
    while pending:
        if time.monotonic() > deadline:
            stuck = ", ".join(f"{LABELS[env]}{name} ({seen.get(name)})" for name in pending)
            print(clifmt.FAIL + f"❌ Timed out after {POLL_TIMEOUT}s waiting for {stuck} to be {state}" + clifmt.END)
            return False
        time.sleep(POLL_INTERVAL)  # checking straight after a signal could catch a server before it changes state
        for name, server_id in list(pending.items()):
            current = get_state(server_id)
            if current != seen.get(name):
                print(clifmt.LIGHT_GRAY + f"  {LABELS[env]}{name}: {current}" + clifmt.END)
                seen[name] = current
            if current == state:
                del pending[name]
    print(clifmt.GREEN + f"✅ All {env.capitalize()} servers are {state}" + clifmt.END)
    return True
