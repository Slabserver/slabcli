import time
from slabcli import config
from slabcli.common.utils import http_request
import json

START_SIGNAL = "start"
STOP_SIGNAL = "stop"
KILL_SIGNAL = "kill"
RESTART_SIGNAL = "restart"

ONLINE_STATE = "running"
OFFLINE_STATE = "offline"

QUERY_INTERVAL = 5   # seconds between checks
QUERY_TIMEOUT = 150  # total seconds

def get_api_cfg():
    """Return the Pterodactyl client API's token and base URL, from config.yml."""
    cfg = config.load_config()
    api_url = cfg["pterodactyl"].get("api_url", "") # Base API URL (e.g., "https://panel.slabserver.org/")
    api_token = cfg["pterodactyl"].get("api_token", "")
    return api_token, api_url

def build_header(token: str) -> dict:
    """
    Builds standard header for Pterodactyl JSON API requests with Bearer authentication.

    :param token: The authentication token
    :return: A dictionary of headers
    """
    return {
    'Authorization': f'Bearer {token}',
    'Accept': 'Application/vnd.pterodactyl.v1+json',
    'Content-Type': 'application/json'
    }

def get_server_status(server_id: str):
    """Return a server's current state from the Pterodactyl API: 'running', 'starting', 'stopping' or 'offline'."""

    api_token, api_url = get_api_cfg()

    # Only use up to first hyphen in UUID
    short_server_id = server_id.split("-", 1)[0]

    header = build_header(api_token)
    url = f"{api_url}{short_server_id}/resources"
    response = http_request("GET", url, header)

    if response.status_code == 200:
        data = response.json()
        return data['attributes']['current_state']
    else:
        raise RuntimeError(f"Unexpected status code: {response.status_code}")


def send_power_signal(server_id, signal):
    """
    Sends a power signal operation to a Pterodactyl server via API.
    
    :param server_id: The server's UUID
    :param signal: Power management signal to send
    :return: None
    :raises: RuntimeError if the request fails or status is unexpected
    """

    api_token, api_url = get_api_cfg()

    # Only use up to first hyphen in UUID
    short_server_id = server_id.split("-", 1)[0]

    url = f"{api_url}{short_server_id}/power"
    header = build_header(api_token)
    body = json.dumps({'signal': signal})

    response = http_request("POST", url, header, body)

    if response.status_code != 204:  # 204 == HTTP No Content
        raise RuntimeError(f"Unexpected status code: {response.status_code}")

def are_servers_at_state(servers, desired_state):
    """Wait until every server in servers ({name: uuid}) is at desired_state, e.g. "offline", checking every
    QUERY_INTERVAL seconds. Returns False if they haven't all got there within QUERY_TIMEOUT seconds."""
    elapsed = 0
    while elapsed < QUERY_TIMEOUT:
        # Wait before checking, as a server checked straight after a power signal may not have reacted to it yet
        time.sleep(QUERY_INTERVAL)
        elapsed += QUERY_INTERVAL
        if all(get_server_status(servers[s]) == desired_state for s in servers):
            print(f"✅ All servers successfully {desired_state}.")
            return True
    print(f"❌ Servers were not successfully {desired_state} within {QUERY_TIMEOUT} seconds")
    return False

def stop_servers(servers) -> bool:
    """Stop each server in servers ({name: uuid}), then wait for them all to be offline. Returns False if they aren't."""
    for s in servers:
        send_power_signal(servers[s], STOP_SIGNAL)
    return are_servers_at_state(servers, OFFLINE_STATE)

def start_servers(servers):
    """Start each server in servers ({name: uuid}), then wait for them all to be running. Returns False if they aren't."""
    for s in servers:
        send_power_signal(servers[s], START_SIGNAL)
    return are_servers_at_state(servers, ONLINE_STATE)

def restart_servers(servers):
    """Restart each server in servers ({name: uuid}), then wait for them all to be running. Returns False if they aren't."""
    for s in servers:
        send_power_signal(servers[s], RESTART_SIGNAL)
    return are_servers_at_state(servers, ONLINE_STATE)
