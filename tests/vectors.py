"""Shared crypto test vectors for Izmir and its apps (fixed keys and IVs, so every implementation must match).

Run ``python tests/vectors.py`` (with ``cryptography`` installed) to rewrite ``tests/vectors.json``; apps copy that
file into their own tests. ``check`` recomputes every value with the plugin's crypto module.
"""

import hashlib
import importlib.util
import json
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent  # tests folder


def load_crypto():
    """The plugin's crypto.py as a standalone module (it has no package imports)."""
    spec = importlib.util.spec_from_file_location("izmir_crypto_vectors", HERE.parent / "crypto.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _hex(n: int, size: int) -> bytes:
    """Deterministic bytes: n, n+1, ... (mod 256)."""
    return bytes((n + i) % 256 for i in range(size))


def build(c) -> dict:
    """Every vector, computed with crypto module ``c``."""
    from cryptography.hazmat.primitives.asymmetric import ec
    v: dict = {}
    key, iv = _hex(1, 32), _hex(100, 12)
    v["aes_gcm"] = {"key": key.hex(), "iv": iv.hex(), "aad": "izmir/v1|test", "plaintext": "hello izmir",
                    "sealed": c.seal(key, b"hello izmir", "izmir/v1|test", iv).hex()}
    v["hkdf"] = {"ikm": _hex(7, 32).hex(), "info": "device", "okm": c.hkdf(_hex(7, 32), "device").hex()}

    # Message envelope with a fixed DEK and IVs.
    kek_id, kek, dek = "0011223344556677", _hex(20, 32), _hex(60, 32)
    conv, mid, sender, mtype = "conv-0001", "msg-00000001", "user", "text"
    body = json.dumps({"text": "Merhaba, Hermes!"}, separators=(",", ":"))
    body_aad, dek_aad = c.msg_aad(conv, mid, sender, mtype, kek_id)
    v["message"] = {"kek_id": kek_id, "kek": kek.hex(), "dek": dek.hex(), "conversation_id": conv, "message_id": mid,
                    "sender": sender, "type": mtype, "body": body, "body_aad": body_aad, "dek_aad": dek_aad,
                    "envelope": {"v": 1, "kek": kek_id, "dek": c.b64e(c.seal(kek, dek, dek_aad, _hex(30, 12))),
                                 "ct": c.b64e(c.seal(dek, body.encode(), body_aad, _hex(40, 12)))}}
    t_aad, t_dek_aad = c.title_aad(conv, kek_id)
    v["title"] = {"kek_id": kek_id, "kek": kek.hex(), "dek": dek.hex(), "conversation_id": conv, "title": "Home",
                  "title_aad": t_aad, "dek_aad": t_dek_aad,
                  "envelope": {"v": 1, "kek": kek_id, "dek": c.b64e(c.seal(kek, dek, t_dek_aad, _hex(50, 12))),
                               "ct": c.b64e(c.seal(dek, b"Home", t_aad, _hex(70, 12)))}}

    # A two-chunk file (64 KB + 100 bytes) with fixed IVs.
    file_key, file_id = _hex(90, 32), "file-0001"
    data = bytes(i % 251 for i in range(c.CHUNK_BYTES + 100))
    blob = (c.seal(file_key, data[:c.CHUNK_BYTES], c.chunk_aad(file_id, 0, False), _hex(110, 12))
            + c.seal(file_key, data[c.CHUNK_BYTES:], c.chunk_aad(file_id, 1, True), _hex(120, 12)))
    v["file"] = {"key": file_key.hex(), "file_id": file_id, "plain_sha256": hashlib.sha256(data).hexdigest(),
                 "plain_rule": "byte i = i mod 251", "plain_size": len(data), "blob": c.b64e(blob),
                 "chunk0_aad": c.chunk_aad(file_id, 0, False), "chunk1_aad": c.chunk_aad(file_id, 1, True)}

    # Pairing with fixed private keys. The device's two keys live in its hardware key store; here they are fixed.
    app_eph = ec.derive_private_key(0x1111, ec.SECP256R1())
    server_static = ec.derive_private_key(0x2222, ec.SECP256R1())
    server_eph = ec.derive_private_key(0x3333, ec.SECP256R1())
    agree_key = ec.derive_private_key(0x4444, ec.SECP256R1())
    sign_key = ec.derive_private_key(0x5555, ec.SECP256R1())
    wrap_eph = ec.derive_private_key(0x6666, ec.SECP256R1())
    app_epk, server_epk = c.b64e(c.public_bytes(app_eph)), c.b64e(c.public_bytes(server_eph))
    es = c.ecdh(app_eph, server_static.public_key())
    ee = c.ecdh(app_eph, server_eph.public_key())
    resp_key = c.pair_resp_key(es, ee)
    req = json.dumps({"code": "ABCD-EFGH", "device_name": "Pixel", "agree_key": c.b64e(c.public_bytes(agree_key)),
                      "sign_key": c.b64e(c.public_bytes(sign_key))}, separators=(",", ":"))
    resp = json.dumps({"device_id": "dev-1"}, separators=(",", ":"))
    wrap_key = c.kek_wrap_key(c.ecdh(wrap_eph, agree_key.public_key()))
    wrapped = {"epk": c.b64e(c.public_bytes(wrap_eph)), "keys": [{"id": kek_id, "key": c.b64e(
        c.seal(wrap_key, kek, c.device_kek_aad(kek_id, "dev-1"), _hex(150, 12)))}]}
    v["pairing"] = {
        "app_private": "1111", "server_static_private": "2222", "server_ephemeral_private": "3333",
        "agree_private": "4444", "sign_private": "5555", "kek_ephemeral_private": "6666",
        "app_epk": app_epk, "server_static_public": c.b64e(c.public_bytes(server_static)), "server_epk": server_epk,
        "es": es.hex(), "ee": ee.hex(), "req_key": c.pair_req_key(es).hex(), "resp_key": resp_key.hex(),
        "request": req, "response": resp,
        "req_box": c.b64e(c.seal(c.pair_req_key(es), req.encode(), c.pair_req_aad(app_epk), _hex(130, 12))),
        "resp_box": c.b64e(c.seal(resp_key, resp.encode(), c.pair_resp_aad(app_epk, server_epk), _hex(140, 12))),
        "kek_wrap_key": wrap_key.hex(),
        "keks_for_device": wrapped, "kek_for_device_aad": c.device_kek_aad(kek_id, "dev-1"),
        "pairing_text": c.pairing_text("192.168.1.30:8790", "ABCD-EFGH", c.public_bytes(server_static), _hex(200, 32)),
        "tls_fingerprint": c.b64e(_hex(200, 32)),
    }

    # Pairing with a passphrase: its key (PBKDF2 over the NFKC form without surrounding spaces; "ﬁ" becomes "fi") is
    # mixed into both pairing keys; the QR carries the passphrase flag and the salt.
    phrase, salt = "  Çok gizli parola ﬁ 7 ", _hex(220, 16)
    psk = c.passphrase_key(phrase, salt)
    v["passphrase"] = {
        "passphrase": phrase, "normalized": "Çok gizli parola fi 7", "salt": salt.hex(),
        "iterations": c.PASSPHRASE_ITERATIONS, "key": psk.hex(), "api_token": c.api_token(psk),
        "req_key": c.pair_req_key(es, psk).hex(), "resp_key": c.pair_resp_key(es, ee, psk).hex(),
        "req_box": c.b64e(c.seal(c.pair_req_key(es, psk), req.encode(), c.pair_req_aad(app_epk), _hex(130, 12))),
        "resp_box": c.b64e(c.seal(c.pair_resp_key(es, ee, psk), resp.encode(), c.pair_resp_aad(app_epk, server_epk),
                                  _hex(140, 12))),
        "pairing_text": c.pairing_text("192.168.1.30:8790", "ABCD-EFGH", c.public_bytes(server_static), _hex(200, 32),
                                       salt=salt),
    }

    # Signatures: a call signed by the device's signing key, and Izmir's answer signed by its pairing key
    # (deterministic ECDSA here, so the file is reproducible; apps must accept any valid signature).
    path, stamp, nonce = "/v1/p/default/cards/msg-00000001/answer?x=1", "1000", c.b64e(_hex(210, 16))
    req_body, resp_body = b'{"value":"yes"}', b'{"message":{"id":"msg-00000001"}}'
    req_text = c.request_string("POST", path, stamp, nonce, req_body)
    resp_text = c.response_string(nonce, 200, resp_body)
    v["signing"] = {
        "sign_public": c.b64e(c.public_bytes(sign_key)), "server_public": c.b64e(c.public_bytes(server_static)),
        "method": "POST", "path": path, "time": stamp, "nonce": nonce, "body": req_body.decode(),
        "body_hash": c.body_hash(req_body), "request_string": req_text,
        "request_signature": c.ecdsa_sign(sign_key, req_text), "status": 200, "response_body": resp_body.decode(),
        "response_string": resp_text, "response_signature": c.ecdsa_sign(server_static, resp_text),
    }
    return v


def check(c, vectors: dict) -> None:
    """Recompute every vector and compare; also decrypt the sealed values back."""
    assert build(c) == vectors, "crypto output differs from tests/vectors.json"
    m = vectors["message"]
    plain = c.open_envelope(m["envelope"], {m["kek_id"]: bytes.fromhex(m["kek"])}.get,
                            lambda k: c.msg_aad(m["conversation_id"], m["message_id"], m["sender"], m["type"], k))
    assert plain.decode() == m["body"]
    f = vectors["file"]
    data = c.unseal_file(bytes.fromhex(f["key"]), f["file_id"], c.b64d(f["blob"]))
    assert hashlib.sha256(data).hexdigest() == f["plain_sha256"]
    s = vectors["signing"]
    assert c.ecdsa_ok(c.b64d(s["sign_public"]), s["request_string"], s["request_signature"])
    assert c.ecdsa_ok(c.b64d(s["server_public"]), s["response_string"], s["response_signature"])
    assert not c.ecdsa_ok(c.b64d(s["sign_public"]), s["response_string"], s["request_signature"])
    pp = vectors["passphrase"]
    assert unicodedata.normalize("NFKC", pp["passphrase"]).strip() == pp["normalized"]
    assert c.parse_pairing(pp["pairing_text"])["s"].hex() == pp["salt"]


if __name__ == "__main__":
    out = HERE / "vectors.json"
    out.write_text(json.dumps(build(load_crypto()), indent=2) + "\n")
    print(f"wrote {out}", file=sys.stderr)
