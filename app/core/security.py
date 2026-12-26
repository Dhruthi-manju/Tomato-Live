
from passlib.context import CryptContext
from datetime import datetime, timedelta, timezone

from jose import jwt, JWTError

from app.core.config import get_settings


settings = get_settings()

pwd_context = CryptContext(
    schemes=["bcrypt"],
    deprecated="auto"
)


# -------------------- PASSWORD HASHING --------------------

def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(
    plain: str,
    hashed: str
) -> bool:

    return pwd_context.verify(plain, hashed)


# -------------------- CREATE JWT TOKEN --------------------

def create_access_token(
    data: dict,
    expires_delta: timedelta | None = None
) -> str:

    to_encode = data.copy()

    expire = datetime.now(timezone.utc) + (
        expires_delta
        or timedelta(minutes=settings.JWT_EXPIRE_MINUTES)
    )

    to_encode.update({
        "exp": expire
    })

    encoded_token = jwt.encode(
        to_encode,
        settings.JWT_SECRET,
        algorithm=settings.JWT_ALGORITHM
    )

    return encoded_token


# -------------------- DECODE JWT TOKEN --------------------

def decode_token(token: str) -> dict | None:

    try:

        payload = jwt.decode(
            token,
            settings.JWT_SECRET,
            algorithms=[settings.JWT_ALGORITHM]
        )

        # Validate subject
        if not payload.get("sub"):
            return None

        return payload

    except JWTError:
        return None
