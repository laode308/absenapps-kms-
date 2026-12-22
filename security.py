from passlib.context import CryptContext
from fastapi import Request

# --- SECURITY CONFIG ---
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

def verify_password(plain_password, hashed_password):
    try:
        return pwd_context.verify(plain_password, hashed_password)
    except:
        return plain_password == hashed_password

def get_password_hash(password):
    return pwd_context.hash(password)

def get_current_user(request: Request):
    # HAPUS bagian print debug
    return request.session.get("user")