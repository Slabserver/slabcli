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

Simply run `install.sh`, which will setup dependencies and install the `slabcli` in editable mode.

As of the time of writing, this CLI is located on the dedi server in `/tools/slabcli`

## Config

SlabCLI depends on a `config.yml` file within the `/slabcli` subdirectory in order to do most tasks.
This should exist on the dedi server at all times, and if you don't have one, then:
- You've lost yours, and another member of staff should have a copy.
- You never had one, and another member of staff should have a copy.
- You never had one, and you're not staff - oops, go away.
- All the staff have lost it, and we're a bit screwed.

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



## Bumping Servers and Plugins

`slabcli bump servers <staging|production>` moves the Survival, Resource and Passage servers to Paper's newest build,
and the Proxy to BungeeCord's newest build. A new Minecraft version's Paper builds are experimental (ALPHA, then BETA)
for their first few weeks, and those are used too - add `--stable` to only use STABLE builds, or `--version 26.4` to
pick the Minecraft version. If Paper needs a newer Java than a server's Docker image has, the server is switched to its
egg's image for that Java, and `slabcli push` then offers to switch Production's servers to match.

`slabcli bump plugins <staging|production>` checks each plugin in `slabcli/plugins.yml` for a newer `.jar`, and
replaces it on every server that already has that plugin - so DiscordSRV is bumped on Survival, Resource and Passage,
and Pl3xMap on Survival only. Plugins that aren't in `plugins.yml` are left as they are. Each plugin's entry says where
it comes from:
- `modrinth: <project>`: the newest version on Modrinth that's marked as working on the servers' Minecraft version
- `github: <owner/repo>`: the newest GitHub release, with `asset: <regex>` to pick its `.jar` if it has several
- `url: <link>`: a link that always serves the newest `.jar`, like a Jenkins `lastSuccessfulBuild`
- `spigot: <resource id>`: paid plugins, which only a logged-in browser can download - SlabCLI just says when there's
  a newer version, which `slabcli bump plugins <staging|production> --file <jar>` then installs wherever that plugin is

Both show what they'd change and ask before changing it (or change nothing with `--dry-run`), then confirm what changed
by checking the servers' `.jar` files again. Normally, bump Staging, test it, then `slabcli push` it to Production.

## Limitations

Anything directly outside the file system of the server must be created ahead of time for a new 'Staging' server to work. This includes, but is probably not exclusive to:
 - Databases
 - Domains

### Database Contents
- Any plugin that uses a database will not have its data synced by SlabCLI. We'd like to address this in the future, but at present this will most notably affect any core Slabserver functionality or plugins that utilise databases, such as those described in our [architecture](https://slabserver.org/documentation/minecraft/server-architecture/).
