[← Docs index](../index.md)

# Setup

- [1. Install and enable](#1-install-and-enable)
- [2. Routes](#2-routes)
- [3. Pair a phone](#3-pair-a-phone)
- [4. Commands](#4-commands)
- [5. Settings and files](#5-settings-and-files)
- [6. Test without a model](#6-test-without-a-model)

## 1. Install and enable

Izmir is installed **once**, in the main profile, and shared by every profile it serves.

```
hermes plugins install serkanmulayim/izmir     # answer y to "Enable 'izmir' now?"
hermes izmir setup
hermes gateway restart
```

`setup` asks (Enter keeps the value in brackets):
1. **How the phone reaches this Hermes** ([routes](#2-routes)), first time only.
2. **Address for your phone** (`host:port`); it goes into the pairing QR.
3. **Profiles to serve** and each one's name in the app. Every served profile keeps its own chats.

Izmir uses only libraries that come with Hermes. If Hermes's messaging extra is missing, `setup` says so and
shows the command: `hermes pm install --extra messaging`.

Without questions (scripts): `hermes izmir setup [<profile>] --app-address <host:port> [--name <name>]
[--host <address>] [--port <port>] [--yes]`.

## 2. Routes

One listener per Hermes, shared by all profiles. Izmir serves HTTPS only, with its own certificate; apps trust
exactly that certificate ([security](security.md)). Two settings decide the route: where Izmir **listens**, and
the **address the phone dials** (it goes into the QR).

| Route | When | Izmir listens on | Also needed | Phone dials |
|---|---|---|---|---|
| SSH tunnel | Hermes in a VM or on a server the phone cannot reach | this machine only (`127.0.0.1`, default) | on a computer the phone can reach: `ssh -N -g -L 8790:127.0.0.1:8790 <user>@<hermes machine>` | that computer's IP and port, e.g. `192.168.1.30:8790` |
| Tailscale | the phone is on your tailnet | this machine only (`127.0.0.1`, default) | on the Hermes machine: `tailscale serve --bg --tcp=8790 tcp://127.0.0.1:8790` (as an administrator) | the Tailscale name, e.g. `my-hermes:8790` |
| Direct | the phone can reach the Hermes machine itself | every network of this machine | for the internet: a forwarded port | the machine's LAN IP (`192.168.1.20:8790`), or its public IP or host name |

`-g` lets other devices (the phone) use the tunnel; without it, only the tunnel computer itself can.

## 3. Pair a phone

```
hermes izmir pair
```

It prints a QR and the same content as text (`izmir1.…`). In the app: scan it (or paste the text) and pair.
One QR covers every served profile. It works once, for 5 minutes, and dies after 5 wrong tries. New phones pair
only this way. Each phone pairs with its own QR; any number of phones can be paired, and each can be revoked on its
own. The handshake: [pairing](encryption-and-pairing-protocol.md#4-pairing).

## 4. Commands

```
hermes izmir status               # shared settings, this profile on/off
hermes izmir devices              # paired phones
hermes izmir revoke <id>          # lock a phone out now; also starts a new encryption key
hermes izmir rotate-keys          # new encryption key for new messages
hermes izmir disable <profile>    # stop serving one profile
hermes plugins update izmir       # update for every profile, then: hermes gateway restart
hermes izmir purge                # delete Izmir's data for every profile (see below)
```

Apps fetch new keys by themselves; older messages stay readable.

**Removing Izmir.** `hermes plugins remove izmir` deletes Izmir's code only; its data (paired devices, keys, chats)
stays in `plugin-data`, so a reinstall keeps every phone paired. To remove everything:
1. `hermes izmir disable <profile>` for each served profile (and `hermes izmir disable` for the main one), then
   `hermes gateway restart`.
2. Optionally `hermes izmir purge`: it deletes Izmir's data folders for every profile, and nothing else. It refuses
   while a profile still serves Izmir or Izmir still answers on its port, shows what it will delete, and asks
   twice. There is no backup: every phone must pair again. `--dry-run` only shows what it would delete.
3. `hermes plugins remove izmir`.

## 5. Settings and files

| Setting | Stored in | Default |
|---|---|---|
| Listen address, port, address for apps | `config.json` (shared) | `127.0.0.1`, 8790, empty |
| `IZMIR_ENABLED`, `IZMIR_NAME` | profile `.env` | written by `setup`; name = profile name |
| `IZMIR_ALLOWED_USERS` | profile `.env` | `owner` (every paired phone acts as `owner`) |

Shared files are in `<main HERMES_HOME>/plugin-data/izmir/`, and each profile's files are in
`<profile HERMES_HOME>/plugin-data/izmir/`. All of them are readable only by the Hermes user:

| File | Content |
|---|---|
| `config.json` | shared settings |
| `deployment.db` | paired phones, pairing codes, encryption keys (sealed) |
| `master.key`, `server_key.pem`, `tls.pem` | master key, pairing key, HTTPS certificate |
| `chats.db`, `blobs/` (per profile) | chats and files, encrypted |

## 6. Test without a model

From a hermes-agent checkout, `tools/echo_gateway.py` runs the real plugin with an echo instead of a model and
prints a pairing QR (type `approve` or `choose` in a chat for a card):

```
PYTHONPATH=$PWD python /path/to/izmir/tools/echo_gateway.py --port 8790 --home /tmp/izmir-echo
python -m pytest /path/to/izmir/tests/test_izmir.py
```

[← Docs index](../index.md)
