"""Password-encrypted data bundle for the reporting site.

The published repository is public, so the data itself is encrypted with
AES-GCM; the key is derived from the report password with PBKDF2. Without
the password the bundle is unreadable, not merely hidden behind a form.
"""
import base64, json, os
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

ITERATIONS = 310_000

def _key(password, salt):
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=ITERATIONS)
    return kdf.derive(password.encode())

def encrypt(obj, password):
    salt, iv = os.urandom(16), os.urandom(12)
    ct = AESGCM(_key(password, salt)).encrypt(iv, json.dumps(obj, ensure_ascii=False).encode(), None)
    return {"v": 1, "iterations": ITERATIONS,
            "salt": base64.b64encode(salt).decode(),
            "iv": base64.b64encode(iv).decode(),
            "ciphertext": base64.b64encode(ct).decode()}

def decrypt(bundle, password):
    salt = base64.b64decode(bundle["salt"]); iv = base64.b64decode(bundle["iv"])
    pt = AESGCM(_key(password, salt)).decrypt(iv, base64.b64decode(bundle["ciphertext"]), None)
    return json.loads(pt)
