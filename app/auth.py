import psycopg
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, EmailStr, Field

from app.db import get_conn
from app.security import create_token, decode_token, hash_password, verify_password

router = APIRouter(prefix="/auth", tags=["auth"])
bearer = HTTPBearer(auto_error=False)


class Credentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    conn=Depends(get_conn),
):
    if creds is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    user_id = decode_token(creds.credentials)
    if user_id is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token")
    row = conn.execute("SELECT id, email FROM users WHERE id = %s", (user_id,)).fetchone()
    if row is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "User not found")
    return row


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(body: Credentials, conn=Depends(get_conn)):
    try:
        row = conn.execute(
            "INSERT INTO users (email, password_hash) VALUES (%s, %s) RETURNING id, email",
            (body.email.lower(), hash_password(body.password)),
        ).fetchone()
    except psycopg.errors.UniqueViolation:
        conn.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Email already registered")
    conn.commit()
    return {"id": str(row["id"]), "email": row["email"]}


@router.post("/login", response_model=TokenOut)
def login(body: Credentials, conn=Depends(get_conn)):
    row = conn.execute(
        "SELECT id, password_hash FROM users WHERE email = %s", (body.email.lower(),)
    ).fetchone()
    if row is None or not verify_password(body.password, row["password_hash"]):
        # Same message for "no such user" and "wrong password" so it does not leak which emails exist.
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password")
    return TokenOut(access_token=create_token(str(row["id"])))


@router.get("/me")
def me(user=Depends(get_current_user)):
    return {"id": str(user["id"]), "email": user["email"]}
