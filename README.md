# SlabCLI

## A simple CLI tool for managing Slabserver server state and more

This repo serves as a simple and basic CLI for the Slabserver Staff Team to
run python tasks for our servers, such as server promotions, external backups,
and potentially even more in the future. 

While this could have simply been a couple of python / shell scripts, that wouldn't
have been _cool_, and so instead we've developed a simple command tool that provides
us with arguments, help flags, good extensibility, and the aforementioned cool factor.

This is very much in early development, and any / all contributions are welcome - so long
as they are cool.

---

## Installation

Simply run `install.sh`, which installs `slabcli` and its dependencies in editable mode, so a `git pull` updates it in place.

As of the time of writing, this CLI is located on the dedi server in `/tools/slabcli`

## Usage

| Command | What it does |
| --- | --- |
| `slabcli push` | Push Staging's tested changes to Production: stops Production, replaces the files and folders that `config.yml` allows, then swaps Staging's config values for Production's |
| `slabcli pull` | Reset Staging to a copy of Production: stops Staging, replaces its files with Production's, then swaps Production's config values for Staging's |
| `slabcli status [production\|staging]` | Show whether each server is running |
| `slabcli start\|stop\|restart <production\|staging>` | Send a power signal to every server in an environment, and wait until they've all finished acting on it |

`push` and `pull` take these options:

- `-n`, `--dry-run` - only show what would change, with no prompts. Every action is prefixed with `[DRY RUN]`, so it's safe to save, e.g. `slabcli pull -n > pull.log`. It lists the files that would be deleted and copied, but config value updates only with `-u`, as they depend on the copied files
- `-u`, `--update-only` - only update config files with values from `config.yml`. No servers are stopped and no files are copied
- `-v`, `--verbose` - also show the config values being replaced. They're hidden by default, as they include passwords and tokens
- `-f`, `--force-reset` (`pull` only) - pull even if Staging and Production run different server jars, which usually means Staging is mid-upgrade

Run `slabcli <command> --help` for more. Output is coloured in a terminal, but plain when saved to a file or when `NO_COLOR` is set.

### Safety checks

Before touching anything, `push` and `pull` check that `config.yml` can't point them at the wrong files: both
environments must list the same servers, each with its own UUID and an existing server folder; every replacement value
must be set on both sides; and keys that share a value must share its replacement too. They then show what they'll act
on, and ask for confirmation. If the destination servers don't all stop within 150 seconds, no files are changed.

## Config

SlabCLI depends on a `config.yml` file within the `/slabcli` subdirectory in order to do most tasks.
This should exist on the dedi server at all times, and if you don't have one, then:
- You've lost yours, and another member of staff should have a copy.
- You never had one, and another member of staff should have a copy.
- You never had one, and you're not staff - oops, go away.
- All the staff have lost it, and we're a bit screwed.

Its sections are:

- `meta` - when each push/pull last ran. SlabCLI keeps this up to date itself
- `pterodactyl` - the panel's client API, for power signals and server state
- `servers` - each environment's server UUIDs, by server name. Their files are in `/srv/daemon-data/<uuid>`
- `replacements.production` / `replacements.staging` - the config values that differ between environments, under
  matching keys. During a sync, every occurrence of a source value in the destination's `.conf`, `.txt`,
  `.properties`, `.yml` and `.yaml` files is replaced with the destination value at the same key. Values are never
  matched inside a longer number, but a bare number like `'7100'` still matches every `7100` in every file - so give
  short values some context where you can, like `'port: 3306'`
- `replacements.allowed_push_paths` / `allowed_push_files` / `allowed_push_filetypes` - which files a push copies
  from Staging to Production: anything whose path inside its server folder (like `plugins/Plan/config.yml`) contains
  an allowed path or file, or ends in an allowed filetype
- `replacements.exempt_push_paths` / `exempt_pull_paths` - anything whose path inside its server folder contains one
  of these is never pushed/pulled, and never has its config values replaced. A pull still deletes them from Staging,
  along with everything else
- `replacements.world_names` - not used by push or pull

### Example Config

<details>
<summary>Click to view a sample <code>config.yml</code> file:</summary>
<br>

```
meta:
  last_pull_cfg: 1791995249
  last_pull_files: 1791995249
  last_push_cfg: 1791031932
  last_push_files: 1791031932
pterodactyl:
  api_token: ptlc_definitelyrealtoken
  api_url: https://panel.slabserver.org/api/client/servers/
replacements:
  allowed_push_files:
  - devs.zip
  - The-Passage.zip
  allowed_push_filetypes:
  - .jar
  - .yml
  allowed_push_paths:
  - SlabserverS4/datapacks
  - resource-world/datapacks
  exempt_pull_paths:
  - InventoryRollbackPlus/backups
  - Plan/serverConfiguration
  - example_config_always_up_to_date.yml
  - world-instances
  exempt_push_paths:
  - paper-remapped
  - VentureChat/PlayerData
  - InventoryRollbackPlus/backups
  - libraries
  - modules
  - LuckPerms/libs
  - LuckPerms/yaml-storage
  - TAB/old_configs
  - world-instances
  production:
    absolute:
      motd: The Etho Community Survival Server!
    address:
      host: 0.0.0.0:25565
      passage: 172.18.0.1:20020
      proxy: slabserver.org:25565
      query_port: '20030'
      resource: 172.18.0.1:20010
      survival: 172.18.0.1:20000
    coreprotect:
      database: s1_coreprotect
      host: 172.18.0.1
      password: definitelyrealpassword
      username: 'mysql-username: coreprotect'
    discordsrv:
      bot_token: fake.psA14OKjL82XoQP.QPKZfzg0IBJ
      chat_channel: '1268892101999984650'
      logs_channel: '596920414232510465'
    husksync:
      database: s1_husksync
      host: 172.18.0.1
      password: anotherrealpassword
      port: 'port: 3306'
      redis_port: '7100'
  staging:
    absolute:
      motd: The Etho Community Staging Server!
    address:
      host: 0.0.0.0:40020
      passage: 172.18.0.1:40040
      proxy: slabserver.org:40020
      query_port: '40025'
      resource: 172.18.0.1:40035
      survival: 172.18.0.1:40020
    coreprotect:
      database: s16_coreprotect
      host: 172.18.0.1
      password: evenmorerealpasswordbutitsstaging
      username: 'mysql-username: u16_coreprotect'
    discordsrv:
      bot_token: real.WStR12IA8oJDVSMZSp0ucAkYx79
      chat_channel: '146702455487463424'
      logs_channel: '146701388234227712'
    husksync:
      database: s18_husksync
      host: 172.18.0.1
      password: anotherrealpasswordbutitsstaging
      port: 'port: 3307'
      redis_port: '7000'
  world_names:
    passage_instances: PassageWarden/instances.db
    passage_names: PassageWarden/config.yml
    passage_worlds: world-instances
    resource_world: resource-world
    survival_world: SlabserverS4
servers:
  production:
    passage: 6acebe92-00ad-437c-971d-29e55f530ef8
    proxy: 303caccc-cc6b-4406-b24d-92d4935d8d97
    resource: 9bc2ae2e-e43f-41b2-97d6-d0ae4252e8c7
    survival: a0fa1525-9d3a-43d3-87b7-36ea14ac5674
  staging:
    passage: 7c461e60-e21a-414c-bc0e-6523fdeea8d1
    proxy: c6d4a63d-b49d-4e32-87ed-58030768ec50
    resource: f49469db-a8f7-476c-ad8a-f7d65fa03867
    survival: acd8da19-a725-47de-a6e6-78178e2d33a1
```
</details>

## Limitations

Anything directly outside the file system of the server must be created ahead of time for a new 'Staging' server to work. This includes, but is probably not exclusive to:
 - Databases
 - Domains

### Database Contents
- Any plugin that uses a database will not have its data synced by SlabCLI. We'd like to address this in the future, but at present this will most notably affect any core Slabserver functionality or plugins that utilise databases, such as those described in our [architecture](https://slabserver.org/documentation/minecraft/server-architecture/).
