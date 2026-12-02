[← Docs index](../index.md)

# Encryption and pairing protocol

- [1. Overview](#1-overview)
- [2. Keys](#2-keys)
- [3. Encryption](#3-encryption)
- [4. Pairing](#4-pairing)
- [5. Key delivery](#5-key-delivery)
- [6. Signed requests and responses](#6-signed-requests-and-responses)
- [7. Key rotation](#7-key-rotation)
- [8. Devices](#8-devices)

## 1. Overview

- Every request travels over HTTPS. Izmir's certificate is self-signed; apps trust exactly the one whose SHA-256
  is in the pairing QR (pinning), with no certificate authority or host name check. On the
  [HTTPS proxy route](setup.md#2-setup), flagged in the QR, HTTPS ends at the proxy and apps
  check its certificate against public certificate authorities and the host name instead.
- Inside HTTPS, message bodies, conversation titles and files are encrypted a second time, end to end, between
  the app and Izmir ([section 3](#3-encryption)).
- Every request after pairing is signed by a key held in the phone's hardware, and every response by Izmir
  ([section 6](#6-signed-requests-and-responses)). No secret travels with a request.
- Optionally, pairing also needs a passphrase that the user types in the app; it is mixed into the pairing keys
  and never sent ([passphrase](#passphrase)).
- The requests themselves are listed in the [API](api.md).

## 2. Keys

All public-key operations use the P-256 elliptic curve (ECDH for key agreement, ECDSA with SHA-256 for
signatures); all encryption is AES-256-GCM. HKDF is HKDF-SHA256 with salt `izmir/v1` and a 32-byte output.

| Key | Type | Held by | Purpose |
|---|---|---|---|
| **Pairing key** | P-256 key pair, long-term | Izmir (`server_key.pem`); its **public** half is `k` in the QR | Authenticates Izmir during pairing; signs every response |
| **Agreement key** | P-256 key pair, long-term, one per app | The app's hardware key store (e.g. the Android Keystore); Izmir keeps the **public** half | Receives KEKs |
| **Signing key** | P-256 key pair, long-term, one per app | The app's hardware key store; Izmir keeps the **public** half | Signs every request |
| **KEK** (key encryption key) | 256-bit random key | Izmir (sealed with the master key) and every paired app | Wraps DEKs. The newest is used for new items; each has a 16-hex-character id |
| **DEK** (data encryption key) | 256-bit random key, one per message or title | Inside each envelope, wrapped with a KEK | Encrypts one message body or title |
| **File key** | 256-bit random key, one per file | Inside the encrypted message that announces the file | Encrypts one file |
| **Master key** | 256-bit random key | Only the Hermes machine (`master.key`) | Seals the KEKs stored in `deployment.db` |
| **One-time keys** `e`, `s`, `x` | P-256 key pairs, used once | `e`: the app; `s`, `x`: Izmir. The private half is discarded after one use; the **public** half travels as `epk` | Pairing (`e`, `s`) and KEK delivery (`x`) |

The private halves of the agreement and signing keys never leave the app's hardware.

```mermaid
flowchart LR
    M["Master key<br/>(Hermes machine only)"] -- "seals at rest" --> K["KEKs"]
    A["Agreement key<br/>(app hardware)"] -- "receives (ECIES)" --> K
    K -- "wraps" --> E["DEK / file key<br/>(one per item)"]
    E -- "encrypts" --> C["Message body, title, file"]
    S["Signing key<br/>(app hardware)"] -- "signs" --> Q["Every request"]
    P["Pairing key<br/>(Izmir)"] -- "signs" --> R["Every response"]
```

## 3. Encryption

Every encryption is **AES-256-GCM** with a 12-byte random IV and a 16-byte tag. A sealed blob is
`IV | ciphertext | tag`, sent as base64url without padding. Every blob has an **AAD** (associated data) that binds
it to its place. The AAD is never sent; both sides rebuild it. `izmir/v1` names the protocol and its version.

| Blob | Key | AAD |
|---|---|---|
| Message body | DEK | `izmir/v1\|msg\|<conversation_id>\|<message_id>\|<sender>\|<type>\|<kek_id>` |
| DEK of a message | KEK | `izmir/v1\|dek\|<message_id>\|<kek_id>` |
| Title | DEK | `izmir/v1\|title\|<conversation_id>\|<kek_id>` |
| DEK of a title | KEK | `izmir/v1\|dek\|title:<conversation_id>\|<kek_id>` |
| File chunk *i* | file key | `izmir/v1\|file\|<file_id>\|<i>\|<1 if last else 0>` |
| KEK for one app | KEK wrap key ([section 5](#5-key-delivery)) | `izmir/v1\|kek\|<kek_id>\|<device_id>` |

**Envelope** (message bodies and titles): `{"v":1, "kek":"<kek_id>", "dek":"<sealed DEK>", "ct":"<sealed body>"}`.
A message body is compact JSON ([API](api.md#3-messages)); a title is UTF-8 text.

**Files** are split into 64 KiB plaintext chunks, each sealed with the file's own key; the encrypted file is the
chunks one after another (an empty file is one empty chunk). The chunk number and the last-chunk flag in the AAD
detect reordered, missing or appended chunks. The file key travels only inside the encrypted message body that
announces the file.

`sender` is `user` or `agent`; with it in the AAD, a reply sent back as the user's own message does not decrypt.
Shared test vectors for app implementations: `tests/vectors.json` (built by `tests/vectors.py`).

## 4. Pairing

Pairing introduces one app to one Izmir: the app learns Izmir's pairing key and certificate, Izmir learns the
app's two public keys, and the app receives its `device_id` and the KEKs.

### The pairing QR

`hermes izmir pair` prints a QR and, under it, the same content as text (`izmir1.…`). An app scans the QR or the
text is pasted into it. The content is `izmir1.` + base64url of these bytes:

| Bytes | Content |
|---|---|
| 1 | length *n* of the address (the only field whose size varies) |
| *n* | `a`: address for apps (`host:port`, UTF-8; empty = the app asks) |
| 9 | `c`: one-time code `XXXX-XXXX` (5 minutes, single use) |
| 33 | `k`: Izmir's pairing **public** key, in compressed form |
| 32 | `t`: SHA-256 of Izmir's TLS certificate (DER), which the app pins |
| 0 or 1 | `f`: flags, present only when not 0. Bit 0: HTTPS proxy route; check the certificate against public CAs and the host of `a` instead of pinning `t`. Bit 1: pairing needs the passphrase. Any other bit: refuse the QR (it comes from a newer Izmir) |
| 0 or 16 | salt of the passphrase, present only with bit 1 |

### Names used in pairing

| Name | What it is |
|---|---|
| `k` | Izmir's pairing public key (from the QR); its private half stays on the Hermes machine |
| `e` | the app's one-time key pair; its private half stays in the app and is discarded after pairing |
| `s` | Izmir's one-time key pair; its private half is discarded after the response |
| `epk` | a one-time **public** key on the wire: `e`'s in the request, `s`'s in the response |
| `es`, `ee` | shared secrets: `es = ECDH(e, k)`, `ee = ECDH(e, s)`; computed by both sides, never sent |
| `p` | the passphrase key ([passphrase](#passphrase)); empty when Izmir has no passphrase |
| `device_id` | Izmir's random id for this app; each paired app has its own |
| box | one AES-256-GCM sealed blob (`IV \| ciphertext \| tag`, base64url) |

### Steps

0. **On the Hermes machine**: `hermes izmir pair` creates a one-time code and prints the QR and the text.
1. **The app** reads the QR (or the pasted text). It creates its agreement key and signing key in its hardware
   key store, and a one-time key pair `e`. It computes `es = ECDH(e, k)` and sends `POST /v1/pair` over HTTPS
   pinned to `t`:
   - `epk`: `e`'s public key (uncompressed, base64url);
   - `box`: `{code, device_name, agree_key, sign_key}` (the two public keys, uncompressed, base64url), sealed with
     `HKDF(es‖p, "pair-req")` and AAD `izmir/v1|pair|req|<epk>`.
2. **Izmir** computes the same `es` from its pairing private key and `epk`, opens the box and redeems the code
   (an unknown, used or expired code is refused). It creates a new `device_id`, stores the two public keys under
   it, creates a one-time key pair `s`, computes `ee = ECDH(s, epk)` and responds:
   - `epk`: `s`'s public key;
   - `box`: `{device_id, current, epk, keys}` (every KEK, locked to the agreement key as in
     [key delivery](#5-key-delivery)), sealed with `HKDF(es‖ee‖p, "pair-resp")` and AAD
     `izmir/v1|pair|resp|<app epk>|<Izmir epk>`.
3. **The app** computes `ee`, opens the box, unlocks the KEKs with its agreement key and discards `e`.

Only the holder of the QR can build a request Izmir accepts, and only the Izmir named in the QR can read it.
`ee` uses two keys that are discarded after pairing, so a later leak of `server_key.pem` does not open recorded
pairings.

### Passphrase

`hermes izmir setup` or `hermes izmir passphrase` can set a pairing passphrase. Izmir keeps only a random 16-byte
salt and `p = PBKDF2-HMAC-SHA256(passphrase, salt, 600000 rounds, 32 bytes)`, over the UTF-8 of the passphrase's
NFKC form without surrounding spaces. The QR carries the salt (flag bit 1); the app asks for the passphrase,
derives `p` and mixes it into both pairing keys. Changing or removing the passphrase affects only later pairings.

With a passphrase, the two unsigned requests also need a token: `X-Izmir-Token: base64url(HKDF(p, "api-token"))`.
Without it, `health` and `pair` answer 403 `passphrase_required` before anything is counted, so strangers can't
use up pairing attempts or codes. A paired app signs `health` instead (no token; the answer is signed too). A
pairing request with the right token but a box not sealed with `p` gets `bad_passphrase` and counts like a wrong
code. The token does not reveal the passphrase, and guessing the passphrase from it also needs the salt, which is
only in the QR.

```mermaid
sequenceDiagram
    autonumber
    participant U as User
    participant A as App
    participant I as Izmir
    U->>I: hermes izmir pair
    Note over I: new one-time code (5 min)
    I-->>A: QR or text: a (address), c (code), k (pairing public key), t (certificate hash), f (flags), salt
    Note over A: create agreement key and signing key in hardware<br/>one-time key pair e, es = ECDH(e, k)<br/>p from the typed passphrase (if flagged)
    A->>I: POST /v1/pair {epk: e public, box(code, name, agree_key, sign_key)}<br/>HTTPS pinned to t
    Note over I: es = ECDH(pairing private key, epk), open the box with p<br/>redeem the code, new device_id, store both public keys<br/>one-time key pair s, ee = ECDH(s, epk)
    I->>A: {epk: s public, box(device_id, current, epk, keys)}<br/>KEKs locked to the agreement key
    Note over A: ee = ECDH(e, s public), open the box<br/>unlock the KEKs in hardware, discard e
```

## 5. Key delivery

KEKs reach an app only locked to its agreement key (ECIES). For each delivery Izmir creates a one-time key pair
`x`, computes `wrap = HKDF(ECDH(x, agreement public key), "kek")` and seals every KEK with `wrap`. The result is
`{current, epk: x's public key, keys:[{id, key}]}`; the app computes the same `wrap` inside its hardware key store.
This happens in the pairing response and in `GET /v1/keys` ([key rotation](#7-key-rotation)).

## 6. Signed requests and responses

The app signs every request after pairing with its signing key (ECDSA P-256 with SHA-256, DER signature,
base64url) and adds four headers:

| Header | Value |
|---|---|
| `X-Izmir-Device` | the `device_id` from pairing |
| `X-Izmir-Time` | Unix time in seconds |
| `X-Izmir-Nonce` | 16 random bytes, base64url, never reused |
| `X-Izmir-Signature` | signature of `izmir/v1\|req\|<METHOD>\|<path?query as sent>\|<time>\|<nonce>\|<body hash>` |

Every response carries `X-Izmir-Signature`: Izmir's pairing key signs
`izmir/v1|resp|<request nonce>|<HTTP status>|<body hash>`. The body hash is the base64url SHA-256 of the body
(of the empty body for none). The app checks it with `k` from the QR and accepts nothing else, so a response is
bound to its request and cannot be forged, changed or replayed. Messages from Hermes reach the app inside these
signed responses.

Every response to a signed request is signed, refusals included (also 426 for an unsupported protocol). Izmir refuses (401): `unauthorized` (unknown or revoked device), `bad_signature`, `replayed` (a
nonce seen before) and `bad_time` (clock more than 5 minutes off; the response adds `server_time`, and the app
corrects its clock and retries once). `health` and `pair` are not signed.

```mermaid
sequenceDiagram
    autonumber
    participant A as App
    participant I as Izmir
    Note over A: time, new nonce<br/>signature by the hardware signing key
    A->>I: request + X-Izmir-Device, -Time, -Nonce, -Signature
    Note over I: check the signature with the stored public key<br/>time ±5 min, nonce not seen, device not revoked
    I->>A: response + X-Izmir-Signature (pairing key)
    Note over A: check the response with k
```

## 7. Key rotation

- A rotation creates a new KEK; new messages and titles use it. Older KEKs stay, so history remains readable.
- It happens with `hermes izmir rotate-keys`, and automatically whenever a device is revoked (so the revoked
  device cannot read anything new).
- An app learns about it when an envelope names a KEK id it does not have. It then calls `GET /v1/keys` and
  receives every KEK, locked to its agreement key ([key delivery](#5-key-delivery)).

```mermaid
sequenceDiagram
    autonumber
    participant A as App
    participant I as Izmir
    Note over I: rotate: new KEK, sealed with the master key
    I->>A: sync response: message envelope with kek = new id
    Note over A: unknown kek id
    A->>I: GET /v1/keys (signed)
    Note over I: one-time key pair x<br/>wrap = HKDF(ECDH(x, agreement key), "kek")
    I->>A: {current, epk, keys:[{id, key}]}
    Note over A: wrap from ECDH in hardware<br/>KEK → DEK → message
```

## 8. Devices

- Any number of apps can be paired with one Izmir. Each pairs with its own QR and gets its own `device_id`,
  agreement key and signing key.
- All paired apps receive the same KEKs, so each can read every conversation; a newly paired app can fetch any
  of the history ([starting on a new device](api.md#4-sync)).
- One pairing covers every profile Izmir serves.
- `hermes izmir devices` lists them; `hermes izmir revoke <id>` locks one out at once and starts a key rotation.

[← Docs index](../index.md)
