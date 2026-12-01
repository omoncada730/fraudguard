"""Autenticación, segundo factor TOTP y gestión de usuarios (RF-08)."""
from __future__ import annotations

import pyotp
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..audit import write_audit
from ..db import get_session
from ..models_db import ROLES, User
from ..security import create_token, get_current_user, hash_password, require_roles, verify_password, verify_totp

router = APIRouter(tags=["autenticación y usuarios"])


class LoginIn(BaseModel):
    email: str
    password: str
    totp: str | None = None


class UserIn(BaseModel):
    email: str
    full_name: str = ""
    password: str = Field(min_length=8)
    role: str = "analista"


def user_out(u: User) -> dict:
    return {"id": u.id, "email": u.email, "full_name": u.full_name, "role": u.role,
            "totp_enabled": u.totp_enabled, "active": u.active, "created_at": u.created_at}


@router.post("/auth/login")
def login(data: LoginIn, s: Session = Depends(get_session)):
    u = s.query(User).filter(User.email == data.email.strip().lower()).first()
    if not u or not u.active or not verify_password(data.password, u.password_hash):
        write_audit(s, data.email, "login_failed", "user", None, {})
        s.commit()
        raise HTTPException(401, "Credenciales inválidas")
    if u.totp_enabled and not verify_totp(u.totp_secret, data.totp):
        raise HTTPException(401, "Se requiere un código de segundo factor válido (totp_required)")
    write_audit(s, u.email, "login", "user", u.id, {"second_factor": u.totp_enabled})
    s.commit()
    return {"access_token": create_token(u), "token_type": "bearer", "user": user_out(u)}


@router.get("/auth/me")
def me(user: User = Depends(get_current_user)):
    return user_out(user)


@router.post("/auth/totp/setup")
def totp_setup(user: User = Depends(get_current_user), s: Session = Depends(get_session)):
    u = s.get(User, user.id)
    u.totp_secret = pyotp.random_base32()
    s.commit()
    uri = pyotp.TOTP(u.totp_secret).provisioning_uri(name=u.email, issuer_name="FraudGuard")
    return {"secret": u.totp_secret, "otpauth_uri": uri}


@router.post("/auth/totp/enable")
def totp_enable(code: str, user: User = Depends(get_current_user), s: Session = Depends(get_session)):
    u = s.get(User, user.id)
    if not verify_totp(u.totp_secret, code):
        raise HTTPException(400, "Código incorrecto")
    u.totp_enabled = True
    write_audit(s, u.email, "totp_enabled", "user", u.id, {})
    s.commit()
    return {"totp_enabled": True}


@router.get("/users")
def list_users(_: User = Depends(require_roles("admin")), s: Session = Depends(get_session)):
    return [user_out(u) for u in s.query(User).order_by(User.id)]


@router.post("/users", status_code=201)
def create_user(data: UserIn, admin: User = Depends(require_roles("admin")), s: Session = Depends(get_session)):
    if data.role not in ROLES:
        raise HTTPException(422, f"Rol inválido. Opciones: {', '.join(ROLES)}")
    email = data.email.strip().lower()
    if s.query(User).filter(User.email == email).first():
        raise HTTPException(409, "El correo ya existe")
    u = User(email=email, full_name=data.full_name, password_hash=hash_password(data.password), role=data.role)
    s.add(u)
    s.flush()
    write_audit(s, admin.email, "user_created", "user", u.id, {"email": email, "role": data.role})
    s.commit()
    return user_out(u)


@router.post("/users/{user_id}/toggle")
def toggle_user(user_id: int, admin: User = Depends(require_roles("admin")), s: Session = Depends(get_session)):
    u = s.get(User, user_id)
    if not u or u.id == admin.id:
        raise HTTPException(400, "Operación no permitida")
    u.active = not u.active
    write_audit(s, admin.email, "user_toggled", "user", u.id, {"active": u.active})
    s.commit()
    return user_out(u)
