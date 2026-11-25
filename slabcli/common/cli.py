import sys

class clifmt:
    """ANSI codes for coloured and styled terminal output, e.g. print(clifmt.FAIL + "Something went wrong")"""
    HEADER = '\033[95m'
    OKBLUE = '\033[94m'
    OKCYAN = '\033[96m'
    OKGREEN = '\033[92m'
    WARNING = '\033[93m'
    FAIL = '\033[91m'
    WHITE = '\033[0m'
    BLACK = "\033[0;30m"
    RED = "\033[0;31m"
    GREEN = "\033[0;32m"
    BROWN = "\033[0;33m"
    BLUE = "\033[0;34m"
    PURPLE = "\033[0;35m"
    CYAN = "\033[0;36m"
    LIGHT_GRAY = "\033[0;37m"
    DARK_GRAY = "\033[1;30m"
    LIGHT_RED = "\033[1;31m"
    LIGHT_GREEN = "\033[1;32m"
    YELLOW = "\033[1;33m"
    LIGHT_BLUE = "\033[1;34m"
    LIGHT_PURPLE = "\033[1;35m"
    LIGHT_CYAN = "\033[1;36m"
    LIGHT_WHITE = "\033[1;37m"
    BOLD = "\033[1m"
    FAINT = "\033[2m"
    ITALIC = "\033[3m"
    UNDERLINE = "\033[4m"
    BLINK = "\033[5m"
    NEGATIVE = "\033[7m"
    CROSSED = "\033[9m"
    END = "\033[0m"

# Only colour output that's shown in a terminal - in output saved to a file, e.g. `slabcli pull -y > pull.log`,
# the colour codes would just be clutter
if not sys.stdout.isatty():
    for code in [name for name in vars(clifmt) if not name.startswith("_")]:
        setattr(clifmt, code, "")

class Abort(Exception):
    """Raised to stop SlabCLI over an expected problem, like a mistake in config.yml or a server that won't stop.
    main() prints its message instead of a traceback, then aborts."""

def abort_cli(subcommand: str):
    """Print that SlabCLI is aborting (and which subcommand, if given), then exit with an error code."""
    if subcommand != "":
        print(clifmt.FAIL + f"Aborting the SlabCLI '{subcommand}' operation")
    else:
        print(clifmt.FAIL + f"Aborting SlabCLI")
    exit(1)