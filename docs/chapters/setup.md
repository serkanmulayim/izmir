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
1. **How the phone reaches this Hermes**: directly, through a forwarder, or through an HTTPS proxy
   ([routes](#2-routes)). Asked on every run.
2. **Address for your phone** (`host:port`); it goes into the pairing QR. For a direct route, this machine's LAN
   IP is suggested. `setup` adds a note when the address does not fit the route.
3. **Profiles to serve** and each one's name in the app. Every served profile keeps its own chats.

Izmir uses only libraries that come with Hermes. If Hermes's messaging extra is missing, `setup` says so and
shows the command: `hermes pm install --extra messaging`.

Without questions (scripts): `hermes izmir setup [<profile>] --app-address <host:port> [--name <name>]
[--host <address>] [--port <port>] [--tls-proxy | --no-tls-proxy] [--yes]`; examples per route are in
[routes](#2-routes).

## 2. Routes

One listener per Hermes, shared by all profiles. A route decides three things: where Izmir **listens**, the
**address the phone dials** (it goes into the QR), and **how the app trusts** the server.

| Route | When | Izmir listens on | Phone dials | Also needed | App trusts |
|---|---|---|---|---|---|
| **1. Directly** | Hermes runs on a computer the phone can reach, e.g. a Mac mini at home | all of this machine's networks | this machine's LAN IP or Tailscale name | for the internet: a port forwarded by the router | certificate pinning |
| **2. Through a forwarder** | Hermes in a VM or on a server; or Tailscale for your tailnet only | this machine only (`127.0.0.1`) | the forwarder | an SSH tunnel on another computer, or `tailscale serve` on this machine | certificate pinning |
| **3. Through an HTTPS proxy** | a public host name, reachable from anywhere (Cloudflare Tunnel, Caddy, nginx) | this machine only (`127.0.0.1`) | the host name, port 443 | the proxy, forwarding to Izmir | public certificate |

**How the app trusts the server.**
- **Certificate pinning** (routes 1 and 2): Izmir makes its own HTTPS certificate. The QR carries its SHA-256
  fingerprint, and the app accepts only that certificate. No certificate authority is involved, so nothing on the
  way can pose as Izmir.
- **Public certificate** (route 3): HTTPS ends at the proxy, which shows a certificate for your host name from a
  public certificate authority. The app checks it like a browser does (authority and host name); a flag in the QR
  tells it to. Content stays end-to-end encrypted and every request and response stays signed with keys from
  pairing, so the proxy cannot read or forge them; it sees which calls are made, their sizes and timing.

Switching to or from route 3 means apps pair again, because they choose how to trust the server when they pair.
Switching between 1 and 2 does not.

**All of this machine's networks** (route 1) means every network interface: Ethernet, Wi-Fi, Tailscale or another
VPN, each with its own address, including one that comes up after Hermes starts (Wi-Fi after a reboot). Anyone
who can reach one of these addresses can connect; only paired apps get past `health` and `pair`.

**Tailscale fits two routes; pick one.** Route 1 is the simplest: phones on your tailnet use this machine's
Tailscale name, and devices on the LAN can reach Izmir too. Route 2 with `tailscale serve` keeps Izmir to your
tailnet only. Don't run `tailscale serve` on Izmir's port with route 1: both would claim it.

### Examples

**Mac mini at home, phone on the same Wi-Fi** (route 1). Give the Mac mini a fixed IP in the router (a DHCP
reservation), so the address in the QR stays valid.

```
Choose 1, 2 or 3 [1]: ⏎
Address for your phone (host:port) [192.168.1.20:8790]: ⏎
```

**Mac mini, phone anywhere through Tailscale** (route 1). Tailscale runs on the Mac mini and on the phone.

```
Choose 1, 2 or 3 [1]: ⏎
Address for your phone (host:port) [192.168.1.20:8790]: my-mac-mini:8790
```

**Tailscale only, not the LAN** (route 2), then once on the Hermes machine, as an administrator:
`tailscale serve --bg --tcp=8790 tcp://127.0.0.1:8790`.

```
Choose 1, 2 or 3 [1]: 2
Address for your phone (host:port): my-mac-mini:8790
```

**Hermes in a VM** (route 2). The computer that hosts the VM (here `192.168.1.30`) runs the tunnel and keeps it
running: `ssh -N -g -L 8790:127.0.0.1:8790 <user>@<vm>`. `-g` lets the phone use the tunnel; without it, only that
computer can.

```
Choose 1, 2 or 3 [1]: 2
Address for your phone (host:port): 192.168.1.30:8790
```

**Cloudflare Tunnel** (route 3). Needs a domain on Cloudflare.

```
Choose 1, 2 or 3 [1]: 3
Address for your phone (host:port): izmir.example.com
```

`setup` then prints the `cloudflared` configuration with your values: `cloudflared` runs on the Hermes machine,
in its `config.yml`:

```
ingress:
  - hostname: izmir.example.com
    service: https://127.0.0.1:8790
    originRequest:
      originServerName: izmir                                   # the name in Izmir's certificate
      caPool: /home/me/.hermes/plugin-data/izmir/tls.pem        # Izmir's own certificate (setup prints the path)
  - service: http_status:404
```

- The hop from Cloudflare to Izmir stays verified: `cloudflared` checks Izmir's own certificate.
- Other proxies (Caddy, nginx): forward to `https://127.0.0.1:8790`, trusting `tls.pem` for the name `izmir`.
- Cloudflare ends a request after about 120 seconds; apps keep their [sync](api.md#4-sync) waits shorter.
- Quick test without a domain: `cloudflared tunnel --url https://127.0.0.1:8790 --origin-server-name izmir
  --origin-ca-pool ~/.hermes/plugin-data/izmir/tls.pem` prints a temporary `*.trycloudflare.com` address, which
  changes on every start (set it with `--app-address <name>:443`).

**Without questions** (scripts), per route:

| Route | Command |
|---|---|
| 1 | `hermes izmir setup --host 0.0.0.0 --app-address 192.168.1.20:8790 --yes` |
| 2 | `hermes izmir setup --host 127.0.0.1 --app-address 192.168.1.30:8790 --yes` |
| 3 | `hermes izmir setup --host 127.0.0.1 --tls-proxy --app-address izmir.example.com:443 --yes` |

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
hermes izmir status               # shared settings, this profile on/off, a live HTTPS self-check
hermes izmir devices              # paired phones
hermes izmir revoke <id>          # lock a phone out now; also starts a new encryption key
hermes izmir rotate-keys          # new encryption key for new messages
hermes izmir disable <profile>    # stop serving one profile
hermes plugins update izmir       # update for every profile, then: hermes gateway restart
hermes izmir purge                # delete Izmir's data for every profile (see below)
```

Apps fetch new keys by themselves; older messages stay readable. Izmir also runs the HTTPS self-check when it starts
and logs an error in the gateway log if it fails.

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
| Listen address, port, address for apps, HTTPS proxy route | `config.json` (shared) | `127.0.0.1`, 8790, empty, off |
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
