import hashlib
import hmac
import secrets
from fastapi import Header, HTTPException

from database import get_user_by_id

# Clé secrète simple pour signer les tokens d'authentification
SECRET_KEY = "chatprod-secret-key-dut"


def hash_password(password: str) -> str:
    """Hache le mot de passe avec un sel aléatoire et PBKDF2-SHA256."""
    salt = secrets.token_hex(16)
    pwd_hash = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 100000).hex()
    return f"{salt}${pwd_hash}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Vérifie qu'un mot de passe correspond au hash stocké en base."""
    try:
        salt, original_hash = stored_hash.split("$")
    except ValueError:
        return False
    new_hash = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 100000).hex()
    return hmac.compare_digest(new_hash, original_hash)


def create_token(user_id: int) -> str:
    """Crée un token signé simple contenant l'id de l'utilisateur."""
    payload = str(user_id)
    signature = hmac.new(SECRET_KEY.encode(), payload.encode(), hashlib.sha256).hexdigest()
    return f"{payload}.{signature}"


def verify_token(token: str):
    """Vérifie la signature du token et retourne l'utilisateur SQLite ou None."""
    if not token or "." not in token:
        return None
    try:
        user_id_str, signature = token.split(".", 1)
        expected = hmac.new(SECRET_KEY.encode(), user_id_str.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            return None
        return get_user_by_id(int(user_id_str))
    except ValueError:
        return None


def get_current_user(authorization: str = Header(None)):
    """Dépendance FastAPI pour protéger les routes HTTP avec un token Bearer."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentification requise")
    token = authorization.replace("Bearer ", "", 1)
    user = verify_token(token)
    if not user:
        raise HTTPException(status_code=401, detail="Token invalide")
    return user
