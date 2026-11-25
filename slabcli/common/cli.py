"""Terminal output: colours, prompts and aborting."""
import os
import sys
import time

# Only colour output going to a terminal, so saved output (e.g. `slabcli pull -n > pull.log`) stays plain text
COLOR = sys.stdout.isatty() and "NO_COLOR" not in os.environ

BOLD, RED, GREEN, YELLOW, MAGENTA, GRAY = "1", "91", "92", "93", "95", "90"


class Abort(Exception):
    """Stops the command, printing its message instead of a traceback."""


def style(text, *codes):
    return f"\033[{';'.join(codes)}m{text}\033[0m" if COLOR and codes else text


def out(text="", *codes):
    print(style(text, *codes))


def warn(text):
    out(text, YELLOW)


def error(text):
    sys.stdout.flush()  # keep the order of output that's saved to one file, e.g. with `> pull.log 2>&1`
    print(style(text, RED), file=sys.stderr)


def heading(text):
    out(f"\n{text}", BOLD)


def confirm(question):
    """Ask a yes/no question. Anything but y/yes is a no, including Ctrl+D."""
    try:
        answer = input(style(f"{question} (y/N) ", BOLD))
    except EOFError:
        print()
        return False
    return answer.strip().lower() in ("y", "yes")


def countdown(seconds, text):
    """Show text alongside a countdown, giving time to hit Ctrl+C."""
    for remaining in range(seconds, 0, -1):
        print(f"\r{style(text, BOLD)} {remaining}s ", end="", flush=True)
        time.sleep(1)
    print()
