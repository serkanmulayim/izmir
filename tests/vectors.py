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


def _reuse(previous: dict, name: str, valid, make):
    """A value that cannot be recomputed (ML-KEM ciphertexts and ML-DSA signatures are random): the one already in
    vectors.json while ``valid(value)`` holds, otherwise a new one from ``make()``."""
    value = previous.get(name)
    try:
        if value is not None and valid(value):
            return value
    except Exception:
        pass
    return make()


def build_pq(c, previous: dict, es: bytes, ee: bytes, app_epk: str, server_epk: str, agree_key, sign_key,
             server_static, wrap_eph, psk: bytes, salt: bytes) -> dict:
    """The post-quantum vectors: fixed seeds for every ML-KEM-1024 and ML-DSA-87 key; the P-256 values are the ones
    of the "pairing" vectors. ``previous``: this section of the current vectors.json (see [_reuse])."""
    server_kem, server_dsa = c.mlkem_private(_hex(1, 64)), c.mldsa_private(_hex(2, 32))
    app_kem = c.mlkem_private(_hex(3, 64))  # the app's one-time ML-KEM key of one pairing
    device_kem, device_dsa = c.mlkem_private(_hex(4, 64)), c.mldsa_private(_hex(5, 32))
    kem_epk = c.b64e(c.mlkem_public(app_kem))
    fingerprint = c.pq_fingerprint(c.mlkem_public(server_kem), c.mldsa_public(server_dsa))

    def ciphertext(name: str, private) -> tuple[str, bytes]:
        """(base64url ciphertext for ``private``'s public key, its secret), kept from the current file if valid."""
        text = _reuse(previous, name, lambda t: len(c.mlkem_decapsulate(private, c.b64d(t))) == 32,
                      lambda: c.b64e(c.mlkem_encapsulate(c.mlkem_public(private))[1]))
        return text, c.mlkem_decapsulate(private, c.b64d(text))

    def signature(name: str, private, text: str) -> str:
        """base64url ML-DSA signature of ``text``, kept from the current file if valid."""
        public = c.mldsa_public(private)
        return _reuse(previous, name, lambda sig: c.mldsa_ok(public, text, sig), lambda: c.mldsa_sign(private, text))

    kem_ct, ps = ciphertext("kem_ct", server_kem)
    server_kem_ct, pe = ciphertext("server_kem_ct", app_kem)
    req_key, resp_key = c.pq_pair_req_key(es, ps), c.pq_pair_resp_key(es, ee, ps, pe)
    req_aad = c.pq_pair_req_aad(app_epk, kem_ct, kem_epk)
    caps = list(c.PQ_CAPS)
    resp_aad = c.pq_pair_resp_aad(app_epk, server_epk, kem_ct, kem_epk, server_kem_ct, caps)
    req = json.dumps({"code": "ABCD-EFGH", "device_name": "Pixel", "agree_key": c.b64e(c.public_bytes(agree_key)),
                      "sign_key": c.b64e(c.public_bytes(sign_key)), "kem_key": c.b64e(c.mlkem_public(device_kem)),
                      "dsa_key": c.b64e(c.mldsa_public(device_dsa)), "caps": caps},
                     separators=(",", ":"))
    resp = json.dumps({"device_id": "dev-1"}, separators=(",", ":"))
    # Key delivery: the P-256 one-time key of the "pairing" vectors and an ML-KEM ciphertext for the device's key.
    kek_id, kek = "0011223344556677", _hex(20, 32)
    kek_ct, kek_secret = ciphertext("kek_ct", device_kem)
    wrap_key = c.pq_kek_wrap_key(c.ecdh(wrap_eph, agree_key.public_key()), kek_secret)
    path, stamp, nonce = "/v1/p/default/cards/msg-00000001/answer?x=1", "1000", c.b64e(_hex(210, 16))
    req_body, resp_body = b'{"value":"yes"}', b'{"message":{"id":"msg-00000001"}}'
    req_text = c.pq_request_string("POST", path, stamp, nonce, req_body)
    resp_text = c.pq_response_string(nonce, 200, resp_body)
    return {
        "hkdf": {"ikm": _hex(7, 32).hex(), "info": "device", "okm": c.pq_hkdf(_hex(7, 32), "device").hex()},
        "server_kem_seed": _hex(1, 64).hex(), "server_kem_public": c.b64e(c.mlkem_public(server_kem)),
        "server_dsa_seed": _hex(2, 32).hex(), "server_dsa_public": c.b64e(c.mldsa_public(server_dsa)),
        "fingerprint": fingerprint.hex(),
        "pairing_text": c.pairing_text("192.168.1.30:8790", "ABCD-EFGH", c.public_bytes(server_static),
                                       _hex(200, 32), pq_fingerprint=fingerprint),
        "pairing_text_passphrase": c.pairing_text("192.168.1.30:8790", "ABCD-EFGH", c.public_bytes(server_static),
                                                  _hex(200, 32), salt=salt, pq_fingerprint=fingerprint),
        "app_kem_seed": _hex(3, 64).hex(), "kem_epk": kem_epk,
        "device_kem_seed": _hex(4, 64).hex(), "device_kem_public": c.b64e(c.mlkem_public(device_kem)),
        "device_dsa_seed": _hex(5, 32).hex(), "device_dsa_public": c.b64e(c.mldsa_public(device_dsa)),
        "caps": caps, "kem_ct": kem_ct, "ps": ps.hex(), "server_kem_ct": server_kem_ct, "pe": pe.hex(),
        "req_aad": req_aad, "resp_aad": resp_aad, "req_key": req_key.hex(), "resp_key": resp_key.hex(),
        "req_key_passphrase": c.pq_pair_req_key(es, ps, psk).hex(),
        "resp_key_passphrase": c.pq_pair_resp_key(es, ee, ps, pe, psk).hex(),
        "request": req, "response": resp,
        "req_box": c.b64e(c.seal(req_key, req.encode(), req_aad, _hex(130, 12))),
        "resp_box": c.b64e(c.seal(resp_key, resp.encode(), resp_aad, _hex(140, 12))),
        "kek_ct": kek_ct, "kek_secret": kek_secret.hex(), "kek_wrap_key": wrap_key.hex(),
        "kek_for_device_aad": c.pq_device_kek_aad(kek_id, "dev-1"),
        "keks_for_device": {"epk": c.b64e(c.public_bytes(wrap_eph)), "pq": {"ct": kek_ct}, "keys": [{
            "id": kek_id, "key": c.b64e(c.seal(wrap_key, kek, c.pq_device_kek_aad(kek_id, "dev-1"), _hex(150, 12)))}]},
        "signing": {
            "method": "POST", "path": path, "time": stamp, "nonce": nonce, "body": req_body.decode(),
            "body_hash": c.pq_body_hash(req_body), "request_string": req_text,
            "request_signature": c.ecdsa_sign(sign_key, req_text),
            "request_signature_pq": signature("request_signature_pq", device_dsa, req_text),
            "status": 200, "response_body": resp_body.decode(), "response_string": resp_text,
            "response_signature": c.ecdsa_sign(server_static, resp_text),
            "response_signature_pq": signature("response_signature_pq", server_dsa, resp_text)},
    }


def build(c, previous: dict | None = None) -> dict:
    """Every vector, computed with crypto module ``c``. ``previous``: the current vectors.json; its random
    post-quantum values are kept while they are valid, so the file stays the same from run to run."""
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
    # Post-quantum mode: the same P-256 keys, plus ML-KEM-1024 and ML-DSA-87 (skipped where they are missing).
    if c.pq_available():
        old = dict((previous or {}).get("post_quantum") or {})
        old.update(old.pop("signing", None) or {})  # _reuse looks names up in one flat dict
        v["post_quantum"] = build_pq(c, old, es, ee, app_epk, server_epk, agree_key, sign_key, server_static,
                                     wrap_eph, psk, salt)
    elif previous and "post_quantum" in previous:
        v["post_quantum"] = previous["post_quantum"]
    return v


def check(c, vectors: dict) -> None:
    """Recompute every vector and compare; also decrypt the sealed values back."""
    assert build(c, vectors) == vectors, "crypto output differs from tests/vectors.json"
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
    if c.pq_available():
        q = vectors["post_quantum"]
        parsed = c.parse_pairing(q["pairing_text_passphrase"])
        assert parsed["q"].hex() == q["fingerprint"] and parsed["s"].hex() == pp["salt"]
        assert c.parse_pairing(q["pairing_text"])["q"].hex() == q["fingerprint"]
        assert c.pq_fingerprint(c.b64d(q["server_kem_public"]), c.b64d(q["server_dsa_public"])).hex() == q["fingerprint"]
        assert c.unseal(bytes.fromhex(q["req_key"]), c.b64d(q["req_box"]), q["req_aad"]).decode() == q["request"]
        qs = q["signing"]
        for public, text, name in ((q["device_dsa_public"], qs["request_string"], "request_signature_pq"),
                                   (q["server_dsa_public"], qs["response_string"], "response_signature_pq")):
            assert c.mldsa_ok(c.b64d(public), text, qs[name])
            assert not c.mldsa_ok(c.b64d(public), text + "x", qs[name])


if __name__ == "__main__":
    out = HERE / "vectors.json"
    old = json.loads(out.read_text()) if out.exists() else None
    out.write_text(json.dumps(build(load_crypto(), old), indent=2) + "\n")
    print(f"wrote {out}", file=sys.stderr)
