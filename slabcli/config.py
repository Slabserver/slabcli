"""SlabCLI's config.yml: loading, saving, and checked access to its sections."""
import os
import shutil
from functools import lru_cache
from importlib.resources import files

import yaml

from slabcli.common.cli import Abort

ENVIRONMENTS = ("production", "staging")


def path():
    # config.yml lives in the package folder, which the editable install keeps inside the repo checkout
    return str(files("slabcli") / "config.yml")


@lru_cache(maxsize=None)
def load():
    """Parse config.yml, once per run."""
    try:
        with open(path(), encoding="utf-8") as f:
            cfg = yaml.safe_load(f)
    except FileNotFoundError:
        raise Abort(f"No config.yml found at {path()} - see the README for where to get one")
    except yaml.YAMLError as e:
        raise Abort(f"config.yml is not valid YAML: {e}")
    if not isinstance(cfg, dict):
        raise Abort("config.yml should be a mapping of settings - see the README for an example")
    return cfg


def save(cfg):
    """Write cfg to config.yml via a temp file, so a failed write can't leave it truncated."""
    tmp = path() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        # allow_unicode keeps text like a MOTD's '§' readable, rather than writing it as '\xA7'
        yaml.safe_dump(cfg, f, default_flow_style=False, sort_keys=False, allow_unicode=True)
    shutil.copymode(path(), tmp)  # it holds secrets, so keep its permissions
    os.replace(tmp, path())


def label(env, name):
    """How a server is named in output, e.g. 'SMP survival' or 'test-survival'."""
    return f"SMP {name}" if env == "production" else f"test-{name}"


def servers(cfg, env):
    """{name: uuid} for an environment's servers, e.g. {'survival': 'c58cb5a9-516c-...'}."""
    servers = (cfg.get("servers") or {}).get(env)
    if not isinstance(servers, dict) or not servers:
        raise Abort(f"config.yml lists no servers under servers.{env}")
    return servers


def path_list(cfg, key):
    """A list of path patterns from the replacements section, e.g. allowed_push_paths."""
    patterns = (cfg.get("replacements") or {}).get(key) or []
    # An empty pattern (or a string, which would be split into letters) matches everything - never what's meant
    if not isinstance(patterns, list) or not all(isinstance(p, str) and p for p in patterns):
        raise Abort(f"replacements.{key} in config.yml must be a list of non-empty paths")
    return patterns


def value_swaps(cfg, source, target):
    """{old: new} for each value that differs between two environments' replacements, e.g.
    {'172.18.0.1:40000': '172.18.0.1:20000'}. Both must define the same keys."""
    replacements = cfg.get("replacements") or {}
    src, dst = replacements.get(source), replacements.get(target)
    if not isinstance(src, dict) or not isinstance(dst, dict):
        raise Abort(f"config.yml needs replacements.{source} and replacements.{target} sections")
    swaps, problems = {}, []

    def walk(src, dst, prefix=""):
        for key in sorted(src.keys() | dst.keys(), key=str):
            key_path = f"{prefix}{key}"
            if key not in src or key not in dst:
                problems.append(f"{key_path} is missing from replacements.{target if key in src else source}")
            elif isinstance(src[key], dict) and isinstance(dst[key], dict):
                walk(src[key], dst[key], f"{key_path}.")
            elif not is_value(src[key]) or not is_value(dst[key]):
                problems.append(f"{key_path} must be a non-empty string or number in both environments")
            else:
                old, new = str(src[key]), str(dst[key])
                # Every match of a value gets the same new value, so keys that share a value must share its new one
                if old not in swaps:
                    swaps[old] = new
                elif swaps[old] != new:
                    problems.append(f"{key_path} has the same value as another key in replacements.{source}, "
                                    f"but a different one in replacements.{target}")

    walk(src, dst)
    if problems:
        raise Abort("Fix these replacements in config.yml before syncing:\n  " + "\n  ".join(problems))
    return {old: new for old, new in swaps.items() if old != new}


def is_value(value):
    # Blank values would be "found" between every character of every file, so they're never valid
    return isinstance(value, (str, int, float)) and not isinstance(value, bool) and str(value).strip() != ""
