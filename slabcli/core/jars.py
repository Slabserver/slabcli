import json
import os
import shutil
import zipfile

import yaml

# The files a plugin .jar describes itself in, in the order each platform reads them: BungeeCord reads bungee.yml
# before plugin.yml, and Paper reads paper-plugin.yml before plugin.yml
DESCRIPTORS = {"proxy": ("bungee.yml", "plugin.yml"), "paper": ("paper-plugin.yml", "plugin.yml")}


def plugin_info(jar, platform):
    """Return a plugin .jar's name and version as its platform ('proxy' or 'paper') reads them, as {name, version} - or
    None if it isn't a plugin for that platform, or can't be read.

    A plugin.yml with an api-version is a Bukkit plugin's, which BungeeCord can't run, so it doesn't count for the
    proxy - BungeeCord plugins either have a bungee.yml, or a plugin.yml without one (like LuckPerms-Bungee's)."""
    try:
        with zipfile.ZipFile(jar) as z:
            for descriptor in DESCRIPTORS[platform]:
                info = yaml.safe_load(z.read(descriptor)) if descriptor in z.namelist() else None
                if not isinstance(info, dict) or not info.get("name"):
                    continue
                if platform == "proxy" and descriptor == "plugin.yml" and "api-version" in info:
                    return None
                return {"name": str(info["name"]), "version": str(info.get("version", "?"))}
    except (OSError, zipfile.BadZipFile, yaml.YAMLError):
        pass
    return None


def installed_plugins(server_folder, platform):
    """Return the plugins in a server's plugins folder, as {lower-case name: {name, version, paths}} - paths being each
    .jar of that plugin, as a leftover copy would need replacing too. Only .jars directly in plugins/ are read, as
    those are the only ones a server loads."""
    plugins = {}
    folder = os.path.join(server_folder, "plugins")
    if not os.path.isdir(folder):
        return plugins
    for file in sorted(os.listdir(folder)):
        path = os.path.join(folder, file)
        if file.lower().endswith(".jar") and os.path.isfile(path):
            info = plugin_info(path, platform)
            if info:
                plugins.setdefault(info["name"].lower(), dict(info, paths=[]))["paths"].append(path)
    return plugins


def minecraft_version(server_jar):
    """Return the Minecraft version a Paper server .jar runs, e.g. '26.3', from the version.json inside it - or None if
    it can't be read."""
    try:
        with zipfile.ZipFile(server_jar) as z:
            return json.loads(z.read("version.json"))["id"]
    except (OSError, KeyError, ValueError, zipfile.BadZipFile):
        return None


def install_jar(new_jar, dest, replaces=()):
    """Copy new_jar to dest, then delete the .jars it replaces (unless one is dest itself), so the server doesn't load
    two copies of a plugin. It's copied to a temporary name and then renamed to dest, so a server never sees half a
    .jar."""
    shutil.copyfile(new_jar, dest + ".part")
    os.replace(dest + ".part", dest)
    for path in replaces:
        if os.path.abspath(path) != os.path.abspath(dest):
            os.remove(path)
