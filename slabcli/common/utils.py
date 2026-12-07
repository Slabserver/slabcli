import os
import hashlib


def file_has_extension(filename, extensions):
    """Return True if filename ends with one of the given extensions."""
    return filename.lower().endswith(tuple(ext.lower() for ext in extensions))

def print_directory_contents(base_dir, ignore):
    """Print the files and folders directly inside base_dir, each as <server folder>/<name> - except any that
    contain one of the paths in ignore."""
    parent_dir = os.path.dirname(base_dir)
    for item in os.listdir(base_dir):
        full_path = os.path.join(base_dir, item)
        rel_path = os.path.relpath(full_path, parent_dir)
        suffix = "/..." if os.path.isdir(full_path) else ""
        if not substring_in_string(ignore, rel_path):
            print(f"  {rel_path}{suffix}")

def substring_in_string(substrings, string):
    """Loop through a list of substrings to determine if any substring is found within a string"""

    substrings_to_check = substrings or []  # empty list to avoid errors
    for substring in substrings_to_check:
        if substring in string:
            return True
    return False

def file_checksum(path, algo="sha256", chunk_size=8192):
    """Return a hash of a file's contents, read in chunks so a large .jar isn't loaded into memory all at once."""
    h = hashlib.new(algo)
    with open(path, "rb") as f:
        while chunk := f.read(chunk_size):
            h.update(chunk)
    return h.hexdigest()

