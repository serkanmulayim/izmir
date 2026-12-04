[← Docs index](../index.md)

# Notifications through ntfy

- [1. What it does](#1-what-it-does)
- [2. The ntfy server](#2-the-ntfy-server)
- [3. Izmir](#3-izmir)
- [4. The phone](#4-the-phone)
- [5. Settings](#5-settings)

## 1. What it does

[ntfy](https://ntfy.sh) is a notification server with its own phone app. With it turned on for a profile, Izmir posts
one fixed notification to an ntfy topic when Hermes writes while no phone is connected, and the ntfy app on the phone
shows it. It is off by default.

```mermaid
sequenceDiagram
    participant H as Hermes
    participant I as Izmir
    participant N as ntfy server
    participant P as ntfy app (phone)
    H->>I: reply, file, approval or question
    I->>I: wait 10 s: does a phone ask for news?
    I->>N: POST /<topic>: "You have messages in Purpie"
    N->>P: notification
```

- **Always the same notification:** title `Purpie`, text `You have messages in Purpie`, the Purpie logo. Nothing
  from a chat, a profile or a device is in it; the messages are read in the app.
- **A connected phone gets none:** an open app (or one that stays connected in the background) asks Izmir for news
  again right after every message, and then Izmir sends nothing.
- **One at a time:** after a notification, the next one is sent only after a phone has asked Izmir for news.
- **Not for notices:** "Hermes is restarting" and "Gateway online" send none.
- `hermes send` and cron jobs that run outside the gateway notify at once (they cannot see whether a phone is
  connected).
- A failing ntfy server does not affect chats; the gateway log says why a notification was not sent.

Why ntfy, and what it sees: [optional dependencies](optional-dependencies.md#3-ntfy).

## 2. The ntfy server

Run it on the Hermes machine, reachable only through [Tailscale](tailscale.md).

1. Install ntfy as [docs.ntfy.sh/install](https://docs.ntfy.sh/install/) shows for your system.
2. Make HTTPS available in your tailnet (Tailscale admin console: DNS → HTTPS certificates), then, as an
   administrator:

   ```
   tailscale serve --bg --https=8443 http://127.0.0.1:2586
   ```

3. `/etc/ntfy/server.yml` (`my-hermes.example.ts.net` is the machine's full Tailscale name):

   ```yaml
   base-url: "https://my-hermes.example.ts.net:8443"
   listen-http: "127.0.0.1:2586"         # this machine only; Tailscale serves it to the tailnet
   auth-file: "/var/lib/ntfy/user.db"
   auth-default-access: "deny-all"       # nobody reads or writes without an account
   cache-file: "/var/cache/ntfy/cache.db"
   cache-duration: "1h"                  # a phone that was offline still gets the notification
   upstream-base-url: "https://ntfy.sh"  # iPhones only: see below. Leave out without an iPhone
   ```

4. Two accounts, one that only writes (Izmir) and one that only reads (phones), then restart ntfy:

   ```
   sudo ntfy user add izmir
   sudo ntfy user add phone
   sudo ntfy access izmir purpie-CHANGE-ME write-only
   sudo ntfy access phone purpie-CHANGE-ME read-only
   sudo systemctl restart ntfy
   ```

   Use your own topic name in place of `purpie-CHANGE-ME` (letters, digits, `-`, `_`).

**iPhones.** iOS wakes an app only through Apple's push service, which the ntfy app reaches through `ntfy.sh`. With
`upstream-base-url` set, your server sends `ntfy.sh` one request per notification holding the message id and a
SHA-256 of the topic's address; the phone then reads the notification from your server
([ntfy: iOS instant notifications](https://docs.ntfy.sh/config/#ios-instant-notifications)). Android phones connect
to your server directly.

## 3. Izmir

`hermes izmir ntfy on` ([setup: the commands](setup.md#6-notifications)) asks:

| Question | Answer |
|---|---|
| ntfy server, as Izmir reaches it | `http://127.0.0.1:2586` |
| Topic | the topic of step 4 above |
| Izmir's ntfy account | `izmir:<its password>`, or an access token (`sudo ntfy token add izmir`) |
| The same ntfy server, as phones reach it | `https://my-hermes.example.ts.net:8443` |
| The phones' ntfy user and password | `phone` and its password |

## 4. The phone

1. Install the ntfy app ([docs.ntfy.sh/subscribe/phone](https://docs.ntfy.sh/subscribe/phone/)).
2. In Purpie: Settings → Notifications → **Notify through ntfy**. Purpie reads the server address, topic and the
   phones' account from Izmir over the paired connection ([API](api.md#2-endpoints)) and shows them.
3. In the ntfy app, add the account for that server (Settings → Manage users), then subscribe to the topic on that
   server. Purpie's **Open in ntfy** fills in server and topic.

A phone without the ntfy app gets no ntfy notifications.

## 5. Settings

In the profile's `.env`; `hermes izmir ntfy` writes them.

| Name | Meaning |
|---|---|
| `IZMIR_NTFY` | `true` turns the notifications on |
| `IZMIR_NTFY_URL` | The ntfy server as Izmir reaches it: `http(s)://host[:port]`, nothing after it |
| `IZMIR_NTFY_TOPIC` | The topic: 1-64 letters, digits, `-` or `_` |
| `IZMIR_NTFY_TOKEN` | Izmir's ntfy account: an access token or `user:password`; empty when the server asks for none |
| `IZMIR_NTFY_APP_URL` | The same server as phones reach it |
| `IZMIR_NTFY_APP_USER`, `IZMIR_NTFY_APP_PASSWORD` | The phones' ntfy account; paired phones read it from Izmir |

Incomplete or malformed settings send nothing; `hermes izmir status` says what is wrong.

[← Docs index](../index.md)
