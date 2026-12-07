import yaml
import logging
from importlib.resources import files
from slabcli.common.cli import Abort

logger = logging.getLogger(__name__)

PLUGIN_SOURCES = ("modrinth", "github", "url", "spigot")  # where plugins.yml can say to get a plugin from

def get_config_path():
    """Return where config.yml is: in the slabcli package folder, next to this file."""
    return files("slabcli").joinpath("config.yml")

def load_config():
    """Read config.yml, returning its settings as a dict."""
    config_path = get_config_path()
    with config_path.open("r") as f:
        config = yaml.safe_load(f)
        return config
    
def set_config(cfg):
    """Save cfg to config.yml in place of its current contents, e.g. to record when a push or pull last ran."""
    with get_config_path().open("w") as f:
        yaml.dump(cfg, f, default_flow_style=False)

def load_plugin_sources():
    """Read plugins.yml (next to config.yml), which says where `slabcli bump plugins` downloads each plugin from,
    returning {plugin name: source}, e.g. {"DiscordSRV": {"modrinth": "discordsrv"}}.

    It's kept apart from config.yml as set_config rewrites that, which would lose plugins.yml's comments. Each entry
    is checked first, so a typo stops SlabCLI rather than leaving that plugin out of date."""
    with files("slabcli").joinpath("plugins.yml").open("r") as f:
        sources = yaml.safe_load(f) or {}
    if not isinstance(sources, dict):
        raise Abort("plugins.yml must list plugins by name, each with its source on the lines below it")
    for name, source in sources.items():
        kinds = [key for key in source if key in PLUGIN_SOURCES] if isinstance(source, dict) else []
        if len(kinds) != 1 or not all(source.values()):
            raise Abort(f"{name} in plugins.yml needs exactly one of {', '.join(PLUGIN_SOURCES)}, with a value")
        unknown = set(source) - {kinds[0], "asset"}
        if unknown or ("asset" in source and kinds[0] != "github"):
            raise Abort(f"{name} in plugins.yml has options it can't use: {', '.join(unknown) or 'asset'} - only "
                        "github takes an asset")
    return sources

def get_path_list(cfg, key):
    """Return a list of paths from config.yml's replacements section, e.g. allowed_push_paths.

    A file matches if its path contains any of them, so they're checked first: an empty path, or one missing its '- '
    (which isn't a list, so would be checked letter by letter), would match every file."""
    paths = cfg["replacements"].get(key) or []
    if not isinstance(paths, list) or not all(isinstance(path, str) and path for path in paths):
        raise Abort(f"replacements.{key} in config.yml must be a list of paths, each on its own '- ' line")
    return paths

def compute_config_replacements(source_cfg, target_cfg):
    """Pair each source value with the target value under the same key, e.g. {"s18_husksync": "s1_husksync"}.

    Values that are the same in both are left out. Also returns True if any key is missing from either side, has an
    unusable value, or shares its source value with another key but not its target value - each is logged as a
    warning, and nothing should be synced until they're fixed."""
    replacements = {}
    targets = {}  # every source value's target value, including unchanged ones, to catch keys that conflict
    invalid_keys = False

    def recurse(source, target, path=""):
        """Compare one level of the two configs, recursing into the sections they both have."""
        nonlocal invalid_keys
        # Keys that exist in both
        common_keys = source.keys() & target.keys()
        for key in common_keys:
            source_val = source[key]
            target_val = target[key]
            full_path = f"{path}.{key}" if path else key
            if isinstance(source_val, dict) and isinstance(target_val, dict):
                recurse(source_val, target_val, full_path)
            elif not is_valid_value(source_val) or not is_valid_value(target_val):
                logger.warning(f"Invalid value in config: {full_path} must be a non-empty string or number in both")
                invalid_keys = True
            else:
                # Every match of a value is swapped for the same target value, so keys that share a source value must
                # share its target value too (values are compared as text, as that's how they're found in files)
                source_val, target_val = str(source_val), str(target_val)
                if targets.setdefault(source_val, target_val) != target_val:
                    logger.warning(f"Conflicting values in config: {full_path} has the same value as another key in the "
                                   "source config, but a different value in the target config")
                    invalid_keys = True
                elif source_val != target_val:
                    replacements[source_val] = target_val

        # Log keys missing in source
        missing_in_source = target.keys() - source.keys()
        for key in missing_in_source:
            full_path = f"{path}.{key}" if path else key
            logger.warning(f"Warning: Missing values in source config: {full_path}")
            invalid_keys = True
        
        # Log keys missing in target
        missing_in_target = source.keys() - target.keys()
        for key in missing_in_target:
            full_path = f"{path}.{key}" if path else key
            logger.warning(f"Missing in target config: {full_path}")
            invalid_keys = True

    recurse(source_cfg, target_cfg)
    return replacements, invalid_keys

def is_valid_value(value):
    """Return True if a replacement value can be swapped as text: a non-empty string or a number.

    An empty value would be "found" between every character of every file, and true/false or lists aren't text
    that appears as-is in a config file."""
    return isinstance(value, (str, int, float)) and not isinstance(value, bool) and str(value).strip() != ""
