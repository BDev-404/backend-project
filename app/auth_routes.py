from flask import Blueprint, current_app, g, request
from sqlalchemy import or_

from .auth import create_access_token, require_auth
from .extensions import db
from .models import User

auth_bp = Blueprint("auth", __name__)


def _json_object():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return None
    return payload


@auth_bp.get("/health")
def health():
    return {"status": "healthy"}


@auth_bp.post("/auth/register")
def register():
    payload = _json_object()
    if payload is None:
        return {"error": "A JSON object is required"}, 400

    username = payload.get("username")
    email = payload.get("email")
    password = payload.get("password")
    if (
        not isinstance(username, str)
        or not isinstance(email, str)
        or not isinstance(password, str)
        or not password
    ):
        return {
            "error": "Valid username, email, and password are required"
        }, 400

    username = username.strip()
    email = email.strip().lower()
    if (
        not username
        or len(username) > 80
        or "@" not in email
        or not email.split("@", 1)[0]
        or not email.split("@", 1)[1]
        or len(email) > 254
    ):
        return {
            "error": "Valid username, email, and password are required"
        }, 400

    existing = User.query.filter(
        or_(User.username == username, User.email == email)
    ).first()
    if existing:
        return {"error": "Username or email is already registered"}, 409

    user = User(username=username, email=email)
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    return {
        "id": user.id,
        "username": user.username,
        "email": user.email,
        "role": user.role,
    }, 201


@auth_bp.post("/auth/login")
def login():
    payload = _json_object()
    if payload is None:
        return {"error": "A JSON object is required"}, 400

    username = payload.get("username")
    password = payload.get("password")
    if (
        not isinstance(username, str)
        or not username.strip()
        or not isinstance(password, str)
        or not password
    ):
        return {"error": "Username and password are required"}, 400

    user = User.query.filter_by(username=username.strip()).first()
    if user is None or not user.check_password(password):
        return {"error": "Invalid username or password"}, 401

    return {
        "access_token": create_access_token(user),
        "token_type": "Bearer",
        "expires_in": current_app.config["JWT_ACCESS_TOKEN_SECONDS"],
    }, 200


@auth_bp.get("/profile")
@require_auth()
def profile():
    user = g.current_user
    return {
        "id": user.id,
        "username": user.username,
        "email": user.email,
    }, 200
