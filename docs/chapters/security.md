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

Threats are grouped by where the attacker is. Each row: the threat, the protection, the detail.

| Attacker | Section |
|---|---|
| On the network path (a proxy, a tunnel or VPN provider, a traffic log) | [2.1](#21-on-the-network-path) |
| At pairing (holds a QR, guesses codes, runs a fake server) | [2.2](#22-at-pairing) |
| Holds a phone, or a copy of its data | [2.3](#23-holding-a-phone-or-a-copy-of-its-data) |
| Holds a copy of Izmir's folder | [2.4](#24-holding-a-copy-of-izmirs-folder) |
| Reaches the API (a stranger, or a paired device) | [2.5](#25-on-the-api) |
| Can break elliptic-curve cryptography, now or later | [2.6](#26-an-attacker-who-can-break-elliptic-curve-cryptography) |

### 2.1 On the network path

| Threat | Protection | Detail |
|---|---|---|
| Reads chats where HTTPS ends or is broken, or in a log | Bodies, titles and files are end-to-end encrypted (AES-256-GCM) | [Encryption](encryption-and-pairing-protocol.md#3-encryption) |
| Changes, moves or replays a message | Each blob is bound to its conversation, message, sender and type (AAD); a changed or moved blob does not decrypt | [Encryption](encryption-and-pairing-protocol.md#3-encryption) |
| Reads ids, sizes or timing | HTTPS; the app trusts only Izmir's certificate (fingerprint in the QR). On the HTTPS proxy route the proxy sees these, not content | [Overview](encryption-and-pairing-protocol.md#1-overview) |
| Forges, changes or replays a request (e.g. an approval answer) | Every request is signed by the device; Izmir refuses unknown, changed, stale (±5 min) and repeated ones. No secret travels | [Signed requests](encryption-and-pairing-protocol.md#6-signed-requests-and-responses) |
| Forges or replays a response | Every response is signed by Izmir and bound to the request's nonce | [Signed requests](encryption-and-pairing-protocol.md#6-signed-requests-and-responses) |

### 2.2 At pairing

| Threat | Protection | Detail |
|---|---|---|
| A fake server | The QR carries Izmir's pairing key; only that server can read the pairing request | [Pairing](encryption-and-pairing-protocol.md#4-pairing) |
| Guessing a code | 10 attempts a minute per server; a code ends after 5 wrong guesses, one use, or 5 minutes | [Limits](api.md#6-errors-and-limits) |
| Gets a QR (a photo, a screen share) and pairs first | Optional passphrase, typed in the app and never sent; without it the QR cannot pair | [Passphrase](encryption-and-pairing-protocol.md#passphrase) |
| Replaces Izmir's post-quantum keys while the app downloads them | The app compares them with the fingerprint in the QR and stops on a difference | [Post-quantum pairing](encryption-and-pairing-protocol.md#steps-in-post-quantum-mode) |
| Forces a capable phone into the weaker mode | The phone's capability list is inside the sealed request and bound into the answer; Izmir refuses P-256 pairing from a phone that lists the post-quantum capabilities | [Capabilities](encryption-and-pairing-protocol.md#capabilities) |

### 2.3 Holding a phone or a copy of its data

| Threat | Protection | Detail |
|---|---|---|
| A copy of the app's data | Device keys stay in the phone's hardware key store, so a copy cannot sign requests or unlock new KEKs | [Keys](#3-keys) |
| A lost phone | `hermes izmir revoke <id>` locks it out at once and starts a new KEK; everything stored is sealed again with it, and the KEK the phone holds is no longer handed out. What the phone already received stays readable on it | [Key rotation](encryption-and-pairing-protocol.md#7-key-rotation) |

### 2.4 Holding a copy of Izmir's folder

| Threat | Protection | Detail |
|---|---|---|
| A copy of the databases and files without `master.key` | Content is stored encrypted; KEKs are sealed with the master key; devices are stored as public keys only | [Keys](#3-keys) |
| A copy of the whole folder, key files included | Only the file permissions (mode 0600) and the machine itself: the keys are in the folder. Hermes also keeps its own plain copy on the same machine | [Where it ends](#1-why-end-to-end-encryption) |
| The key files, plus recorded traffic or an old copy of the data | Nothing: Izmir keeps every KEK it ever used, so such a copy can be decrypted, also for chats deleted since | [Key rotation](encryption-and-pairing-protocol.md#re-locking-stored-items) |

### 2.5 On the API

| Threat | Protection | Detail |
|---|---|---|
| A stranger calls the API | Everything except `health`, `pq-keys` and `pair` needs a paired device's signature | [API](api.md#2-endpoints) |
| A stranger probes Izmir or floods pairing | With a passphrase, the unsigned requests answer only with the token derived from it | [Passphrase](encryption-and-pairing-protocol.md#passphrase) |
| A paired device reaches admin functions | It can chat, and change two of Izmir's own settings of a profile: its name in apps, and whether apps are served (never the last profile; serving it again needs the Hermes machine). No Hermes config, approval or shell endpoints | [API](api.md#2-endpoints) |

### 2.6 An attacker who can break elliptic-curve cryptography

A large quantum computer would break P-256. The attacker can act later on traffic recorded today (reading), or
live once such a machine exists (forging). Izmir therefore pairs every device that supports it in
[post-quantum mode](encryption-and-pairing-protocol.md#the-two-modes): ML-KEM-1024 and ML-DSA-87 next to P-256. There is nothing to turn on.

**Protection is per device.** A phone that cannot do it (older than Android 17 or iOS 26, or an older app
version) pairs with P-256 and is always accepted. See each device's mode with `hermes izmir devices`
(`post-quantum` or `P-256`), or in the app: Settings, the Hermes.

| For a device paired in post-quantum mode | Protected |
|---|---|
| Recorded pairing and key deliveries are opened later, which would give the KEKs and so the content | Yes: every key also depends on an ML-KEM-1024 secret |
| Requests are forged in the device's name | Yes: Izmir also checks an ML-DSA-87 signature |
| Izmir's responses are forged | Yes: the app also checks Izmir's ML-DSA-87 signature |
| The phone is pushed down to P-256 at pairing | Yes: its capability list is inside the sealed request and bound into the answer ([capabilities](encryption-and-pairing-protocol.md#capabilities)) |

What is not protected:

| Not protected | Why | What to do |
|---|---|---|
| HTTPS (TLS) | Unchanged: Izmir's certificate is P-256. Someone who breaks it reads ids, sizes and timing, not content | Nothing in Izmir; content stays end-to-end encrypted |
| Phones older than Android 17 or iOS 26, and older app versions | They pair with P-256 | Update the phone's system and the app, then pair again |
| Devices paired before post-quantum mode existed | They stay in P-256 mode | Pair again (the app says so), then `hermes izmir revoke <old id>` |
| Everything, while one P-256 device is paired | All devices share the KEKs; the KEKs sent to a P-256 device are protected by P-256 only | Revoke the P-256 devices shown by `hermes izmir devices` (this also starts a new KEK) |
| Content from before | KEKs that were once delivered with P-256 stay exposed to a recording of that delivery | A new KEK (`revoke` or `rotate-keys`) covers new messages only |
| A Hermes whose Python lacks the algorithms | Every device pairs with P-256; `hermes izmir status` says why | Update Hermes (its `cryptography` needs OpenSSL 3.5 or newer) |
| The P-256 half of the hybrid | It stays on purpose: an attacker must break both P-256 and the post-quantum algorithm, so a flaw in the newer algorithms alone does not help | Nothing |

Content itself is AES-256-GCM in both modes. A quantum computer does not break AES-256 as it breaks P-256: the
known attack (Grover's algorithm) leaves it at about 128-bit strength.

## 3. Keys

Keys of every deployment:

| Key | Where | Purpose |
|---|---|---|
| Master key | `master.key` on the Hermes machine | Seals the KEKs in `deployment.db` |
| Pairing key (P-256) | `server_key.pem` on the Hermes machine; public half in each QR | Authenticates Izmir during pairing; signs every response |
| TLS certificate | `tls.pem` on the Hermes machine; its fingerprint in each QR | HTTPS for every request (on the proxy route, from the proxy to Izmir) |
| Device keys (P-256) | The app's hardware key store; Izmir keeps the public halves | Agreement key: receives KEKs. Signing key: signs every request |
| Passphrase key | `passphrase.json` on the Hermes machine (only the salt and the derived key) | Mixed into the pairing keys, when a passphrase is set |
| KEKs | Izmir (sealed) and every paired app | Wrap the per-message DEKs |
| DEK / file key | Inside each envelope / message | Encrypts one message, title or file |

Added for [post-quantum mode](encryption-and-pairing-protocol.md#the-two-modes) (on every Hermes whose Python has the algorithms):

| Key | Where | Purpose |
|---|---|---|
| Izmir's ML-KEM-1024 key | `server_mlkem.key` on the Hermes machine (mode 0600, created on first use); a fingerprint of both public keys in each QR | Second secret of pairing |
| Izmir's ML-DSA-87 key | `server_mldsa.key` on the Hermes machine (mode 0600, created on first use) | Second signature on responses to post-quantum devices |
| Device ML-KEM-1024 key | iOS: Secure Enclave. Android: in the app's data, encrypted by a hardware-held AES key (Android has no ML-KEM) | Second secret of every KEK delivery |
| Device ML-DSA-87 key | iOS: Secure Enclave. Android: the Keystore where its hardware supports ML-DSA, otherwise stored like the ML-KEM key (the app's Settings says which) | Second signature on every request |

`hermes izmir rotate-keys` starts a new KEK and seals everything stored again with it
([key rotation](encryption-and-pairing-protocol.md#7-key-rotation)). Terms: [keys](encryption-and-pairing-protocol.md#2-keys).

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
