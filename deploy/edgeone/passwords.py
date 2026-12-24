"""Python stdlib scrypt in Werkzeug's storage format. No third-party runtime dependencies."""
import hashlib
import secrets

def generate_password_hash(password, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.scrypt(password.encode(), salt=salt.encode(), n=32768, r=8,
                            p=1, dklen=64, maxmem=64*1024*1024)
    return "scrypt:32768:8:1$" + salt + "$" + digest.hex()


def check_password_hash(encoded, password):
    fields = encoded.split("$")
    if len(fields) != 3 or fields[0] != "scrypt:32768:8:1" or not fields[1]:
        return False
    return secrets.compare_digest(encoded, generate_password_hash(password, fields[1]))
