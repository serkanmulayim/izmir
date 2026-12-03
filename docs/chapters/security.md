[← Docs index](../index.md)

# Security

- [1. Why end-to-end encryption](#1-why-end-to-end-encryption)
- [2. What is protected](#2-what-is-protected)
- [3. Keys](#3-keys)
- [4. Out of scope](#4-out-of-scope)

## 1. Why end-to-end encryption

Every request travels over HTTPS, and the content inside it is encrypted a second time, end to end, between the
app and Izmir.

- **Attacks are very cheap, and getting cheaper.** AI tools make it faster to find and exploit weaknesses in
  networks, proxies and TLS setups. A second, independent layer means one broken link is not enough to read your
  conversations.
- **HTTPS can end before Izmir.** Services that put Hermes on the internet, such as Cloudflare Tunnel or other
  reverse proxies ([HTTPS proxy route](setup.md#2-setup)), terminate TLS on their own servers and read
  the traffic there. With end-to-end encryption, what they see is ciphertext: messages, chat names and files stay
  readable only to your app and your Izmir, whichever route connects them.
- **HTTP middleware can log what passes through.** Proxies, load balancers and debugging tools in front of a
  service often write request and response bodies to their logs in plain text. With end-to-end encryption,
  those logs hold only ciphertext.

With [Tailscale](tailscale.md), content is encrypted three times: Tailscale's own tunnel (WireGuard), HTTPS, and
end-to-end encryption.

**On the device.** Content reaches an app already encrypted. An app can keep it exactly as received and open it
only for display, so its local copy is encrypted at rest without extra work, with the keys protected by the
device's key store.

**Where it ends.** End-to-end encryption protects data between the app and Izmir. Izmir stores messages and files
encrypted, exactly as apps receive them, so it can deliver them to any paired device without encrypting them again;
its keys are on the same machine. Hermes itself works with plain content and keeps its own session history, media
cache and logs, so data at rest on the Hermes machine is protected only as well as that machine is.

## 2. What is protected

| Threat | Protection |
|---|---|
| Someone who ends or breaks HTTPS on the path (a proxy, a tunnel or VPN provider), or a log of the traffic, reads chats | Message bodies, titles and files are end-to-end encrypted between the app and Izmir with AES-256-GCM ([encryption](encryption-and-pairing-protocol.md#3-encryption)) |
| Someone on the path changes, moves or replays a message into another place | GCM tags with AAD bound to conversation, message, sender and type; a changed or moved blob does not decrypt |
| A fake server during pairing | The QR carries Izmir's pairing key; only that server can read the pairing request |
| Someone on the path reads ids or sizes | HTTPS only; the app trusts exactly Izmir's certificate (its fingerprint is in the QR). On the HTTPS proxy route, the proxy you chose sees ids, sizes and timing, not content |
| Someone calls the API, or replays, changes or forges a request (e.g. an approval answer) | Every request except `health`/`pair` is signed by the app's signing key, which never leaves the phone's hardware; Izmir refuses unknown, changed, stale (±5 min) and repeated requests. No secret travels with a request ([signed requests](encryption-and-pairing-protocol.md#6-signed-requests-and-responses)) |
| Someone on the path forges or replays Izmir's responses | Every response is signed with Izmir's pairing key and bound to the request's nonce; the app refuses unsigned or changed responses |
| A copy of the app's data | The device keys stay in the phone's hardware key store, so a copy cannot sign requests or unlock new KEKs |
| Guessing a pairing code | 10 attempts/minute per server; a code dies after 5 wrong guesses, after use, and after 5 minutes |
| Someone gets a pairing QR (a photo, a screen share) and pairs first | An optional pairing passphrase, typed in the app and never sent: without it the QR cannot pair ([passphrase](encryption-and-pairing-protocol.md#passphrase)). An additional measure: every later request is already signed by a paired device's key, so the passphrase guards the one step before a device has its key |
| Strangers who reach the port probe Izmir or flood pairing | With a passphrase, `health` and `pair` answer only requests with the token derived from it (or, for `health`, signed by a paired device); everything else needs a device signature |
| A lost phone | `izmir revoke <id>` locks it out at once and starts a new KEK, so it cannot read new messages |
| A copy of Izmir's folder alone (e.g. a backup) | Stored encrypted; KEKs are sealed with the master key (file mode 0600); devices are stored only as public keys. Hermes keeps its own plain copy on the same machine ([where it ends](#1-why-end-to-end-encryption)) |
| The API reaches admin functions | Chat requests, plus two that change only Izmir's own settings of a profile: its name in apps, and whether apps are served (a paired device can remove a profile from apps, never the last one; serving it again needs the Hermes machine). No Hermes config, approval or shell endpoints |

## 3. Keys

| Key | Where | Purpose |
|---|---|---|
| Master key | `master.key` on the Hermes machine | Seals the KEKs in `deployment.db` |
| Pairing key (P-256) | `server_key.pem` on the Hermes machine; public half in each QR | Authenticates Izmir during pairing; signs every response |
| TLS certificate | `tls.pem` on the Hermes machine; its fingerprint in each QR | HTTPS for every request (on the proxy route, from the proxy to Izmir) |
| Device keys (P-256) | The app's hardware key store; Izmir keeps the public halves | Agreement key: receives KEKs. Signing key: signs every request |
| Passphrase key | `passphrase.json` on the Hermes machine (only the salt and the derived key) | Mixed into the pairing keys, when a passphrase is set |
| KEKs | Izmir (sealed) and every paired app | Wrap the per-message DEKs |
| DEK / file key | Inside each envelope / message | Encrypts one message, title or file |

`izmir rotate-keys` starts a new KEK for new messages; apps fetch it by themselves ([key rotation](encryption-and-pairing-protocol.md#7-key-rotation)). Terms: [keys](encryption-and-pairing-protocol.md#2-keys).

## 4. Out of scope

The models Hermes uses: the language model and any speech-to-text or text-to-speech model. A malicious or
compromised model (bad weights, a supply-chain attack on a model or its packages, or a provider that is not
trustworthy) sees the plain content Hermes gives it and can shape Hermes's answers and tool calls. Izmir protects
the content between your app and Hermes; what a model reads and does is decided by Hermes and its configuration
(which models and providers it uses, and command approvals, which Izmir shows as cards).

How Hermes is sandboxed: what its tools may do on the machine (run commands, read and write files, reach the
network) is set by Hermes's own configuration, such as its terminal environment and approvals. Izmir runs inside
the Hermes gateway with the same rights as Hermes and adds no isolation of its own.

[← Docs index](../index.md)
