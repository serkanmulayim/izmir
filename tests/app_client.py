"""A reference Izmir app in Python: pairing handshake, encrypted messages, titles and files.

Used by the tests to play the phone; it also documents, in code, what an app has to do.
"""

import json
import secrets
import time
import uuid
from typing import Any, Optional

import httpx
from cryptography.hazmat.primitives.asymmetric import ec


class Signer(httpx.Auth):
    """Signs every call with the device's signing key and checks Izmir's signature on every answer."""

    requires_request_body = True  # the signature covers the body
    requires_response_body = True  # so does the answer's

    def __init__(self, app: "App") -> None:
        self.app = app  # the paired app whose keys sign

    def auth_flow(self, request: httpx.Request):
        """Add the signature headers, send, then verify the answer (CryptoError if it is not Izmir's)."""
        if request.url.path == "/v1/pair":  # the only call a paired app never signs (health is signed, as in apps)
            yield request
            return
        c = self.app.c
        timestamp, nonce = str(int(time.time()) + self.app.clock_offset), c.b64e(secrets.token_bytes(c.NONCE_BYTES))
        request.headers.update({"X-Izmir-Device": self.app.device_id, "X-Izmir-Time": timestamp,
                                "X-Izmir-Nonce": nonce})
        request.headers["X-Izmir-Signature"] = c.ecdsa_sign(self.app.sign_key, c.request_string(
            request.method, request.url.raw_path.decode(), timestamp, nonce, request.content))
        response = yield request
        signature = response.headers.get("X-Izmir-Signature", "")
        if not c.ecdsa_ok(self.app.server_key, c.response_string(nonce, response.status_code, response.content),
                          signature):
            raise c.CryptoError(f"unsigned or changed answer (HTTP {response.status_code})")


class App:
    """One paired app: its device id, its two key pairs (stand-ins for hardware-held keys) and the KEKs, talking
    to Izmir through an httpx.AsyncClient."""

    def __init__(self, http, crypto) -> None:
        self.http = http  # httpx.AsyncClient with base_url set
        if http is not None:
            http.headers["X-Izmir-Protocol"] = "1"  # the protocol this client speaks
        self.c = crypto  # the plugin's crypto module (same code the server uses)
        self.device_id = ""  # this app's id on the server
        self.agree_key = ec.generate_private_key(ec.SECP256R1())  # KEKs are locked to it
        self.sign_key = ec.generate_private_key(ec.SECP256R1())  # signs every call
        self.server_key = b""  # Izmir's pairing key from the QR; checks every answer
        self.keks: dict[str, bytes] = {}  # kek id → key
        self.current = ""  # KEK for new items
        self.clock_offset = 0  # seconds added to this computer's clock (tests move it)

    # -- pairing -------------------------------------------------------------------------

    def parse(self, text: str) -> dict[str, Any]:
        """Contents of a pairing text: {a: app address, c: code, k: server public key, t: certificate hash,
        f: flags, s: passphrase salt or None}."""
        return self.c.parse_pairing(text)

    async def pair(self, text: str, device_name: str = "device", code: Optional[str] = None,
                   passphrase: Optional[str] = None):
        """Run the pairing handshake; on success keep the device id and KEKs and sign every later call.
        ``passphrase``: typed by the user when the QR asks for one. Returns the httpx response."""
        data = self.parse(text)
        psk = self.c.passphrase_key(passphrase, data["s"]) if passphrase is not None and data["s"] else b""
        self.server_key = data["k"]
        eph = ec.generate_private_key(ec.SECP256R1())
        epk = self.c.b64e(self.c.public_bytes(eph))
        es = self.c.ecdh(eph, self.c.load_public(self.server_key))
        req = json.dumps({"code": code if code is not None else data["c"], "device_name": device_name,
                          "agree_key": self.c.b64e(self.c.public_bytes(self.agree_key)),
                          "sign_key": self.c.b64e(self.c.public_bytes(self.sign_key))}).encode()
        box = self.c.seal(self.c.pair_req_key(es, psk), req, self.c.pair_req_aad(epk))
        headers = {"X-Izmir-Token": self.c.api_token(psk)} if psk else {}
        r = await self.http.post("/v1/pair", json={"epk": epk, "box": self.c.b64e(box)}, headers=headers)
        if r.status_code != 200:
            return r
        resp = r.json()
        resp_key = self.c.pair_resp_key(es, self.c.ecdh(eph, self.c.load_public(self.c.b64d(resp["epk"]))), psk)
        self.paired = json.loads(self.c.unseal(resp_key, self.c.b64d(resp["box"]),
                                               self.c.pair_resp_aad(epk, resp["epk"])))
        self.device_id = self.paired["device_id"]
        self.http.auth = Signer(self)
        self._take_keys(self.paired)
        return r

    def _take_keys(self, data: dict[str, Any]) -> None:
        """Unlock the KEKs of a pairing or /v1/keys answer with the key-agreement key."""
        wrap = self.c.kek_wrap_key(self.c.ecdh(self.agree_key, self.c.load_public(self.c.b64d(data["epk"]))))
        for item in data["keys"]:
            self.keks[item["id"]] = self.c.unseal(wrap, self.c.b64d(item["key"]),
                                                  self.c.device_kek_aad(item["id"], self.device_id))
        self.current = data["current"]

    async def refresh_keys(self) -> None:
        """Fetch KEKs again (after a rotation)."""
        r = await self.http.get("/v1/keys")
        assert r.status_code == 200, r.text
        self._take_keys(r.json())

    # -- messages --------------------------------------------------------------------------

    def seal_body(self, conv: str, mid: str, mtype: str, body: dict, sender: str = "user") -> dict:
        """Envelope of a message body."""
        return self.c.seal_json(self.current, self.keks[self.current], body,
                                lambda k: self.c.msg_aad(conv, mid, sender, mtype, k))

    async def send(self, profile: str, conv: str, text: str, mid: Optional[str] = None):
        """Send a text message; returns the httpx response."""
        mid = mid or uuid.uuid4().hex
        return await self.http.post(f"/v1/p/{profile}/messages", json={
            "id": mid, "conversation_id": conv, "type": "text", "enc": self.seal_body(conv, mid, "text", {"text": text})})

    async def upload(self, profile: str, conv: str, data: bytes) -> tuple[Any, str, bytes]:
        """Encrypt and upload a file; returns (response, file id, file key)."""
        file_id, key = uuid.uuid4().hex, self.c.new_key()
        r = await self.http.post(f"/v1/p/{profile}/files", params={"conversation_id": conv, "id": file_id},
                                 content=self.c.seal_file(key, file_id, data))
        return r, file_id, key

    async def send_file(self, profile: str, conv: str, file_id: str, key: bytes, name: str, mime: str, size: int,
                        caption: str = "", voice: bool = False):
        """Send a message carrying an uploaded file."""
        mid = uuid.uuid4().hex
        body = {"file_id": file_id, "key": self.c.b64e(key), "name": name, "mime": mime, "size": size,
                "caption": caption, "voice": voice}
        return await self.http.post(f"/v1/p/{profile}/messages", json={
            "id": mid, "conversation_id": conv, "type": "file", "enc": self.seal_body(conv, mid, "file", body)})

    async def download(self, profile: str, file_id: str, key: bytes) -> bytes:
        """Download and decrypt a file."""
        r = await self.http.get(f"/v1/p/{profile}/files/{file_id}")
        assert r.status_code == 200, r.text
        return self.c.unseal_file(key, file_id, r.content)

    def open_message(self, m: dict) -> dict:
        """A wire message with ``body`` decrypted."""
        if m["enc"]["kek"] not in self.keks:
            raise self.c.CryptoError("unknown key")
        body = self.c.open_json(m["enc"], self.keks.get,
                                lambda k: self.c.msg_aad(m["conversation_id"], m["id"], m["sender"], m["type"], k))
        return {**m, "body": body}

    def open_conversation(self, conv: dict) -> dict:
        """A wire conversation with ``title`` decrypted."""
        title = self.c.open_envelope(conv["title"], self.keks.get, lambda k: self.c.title_aad(conv["id"], k))
        return {**conv, "title": title.decode()}

    async def sync(self, profile: str, cursor: int = 0, wait: int = 0) -> dict:
        """One sync call with message bodies and titles decrypted."""
        r = await self.http.get(f"/v1/p/{profile}/sync", params={"cursor": cursor, "wait": wait})
        assert r.status_code == 200, r.text
        out = r.json()
        for e in out["events"]:
            if e["kind"] == "message":
                e["data"] = self.open_message(e["data"])
            elif e["kind"] == "conversation":
                e["data"] = self.open_conversation(e["data"])
        return out

    async def conversations(self, profile: str) -> list[dict]:
        """Current conversations from the whole sync history (titles decrypted), most recent first."""
        found: dict[str, dict] = {}
        for e in (await self.sync(profile))["events"]:
            if e["kind"] == "conversation":
                found[e["data"]["id"]] = e["data"]
            elif e["kind"] == "conversation_deleted":
                found.pop(e["data"]["id"], None)
        return sorted(found.values(), key=lambda c: c["updated"], reverse=True)

    async def rename_profile(self, profile: str, name: str):
        """Rename a profile for every device."""
        return await self.http.patch(f"/v1/p/{profile}", json={"name": name})

    async def remove_profile(self, profile: str):
        """Stop serving a profile in apps."""
        return await self.http.delete(f"/v1/p/{profile}")

    async def rename(self, profile: str, conv: str, title: str):
        """Rename a conversation (encrypted title)."""
        env = self.c.seal_envelope(self.current, self.keks[self.current], title.encode(),
                                   lambda k: self.c.title_aad(conv, k))
        return await self.http.patch(f"/v1/p/{profile}/conversations/{conv}", json={"title": env})
