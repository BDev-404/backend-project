from flask import Blueprint, current_app, g, request
from sqlalchemy import or_

from .auth import create_access_token, require_auth
from .extensions import db
from .models import ExerciseProtocol, User

protocols_bp = Blueprint("protocols", __name__)


@protocols_bp.get("/")
def index():
    return {"message": "Protocols API"}


@protocols_bp.get("/health")
def health():
    return {"status": "healthy"}


def _json_object():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return None
    return payload


def _protocol_json(protocol):
    return {
        "id": protocol.id,
        "name": protocol.name,
        "description": protocol.description,
    }


def _assigned_users(usernames):
    if not isinstance(usernames, list) or any(
        not isinstance(username, str) or not username.strip()
        for username in usernames
    ):
        return None

    normalized = {username.strip() for username in usernames}
    users = User.query.filter(User.username.in_(normalized)).all()
    if len(users) != len(normalized):
        return None
    return users


def _valid_name(name):
    return isinstance(name, str) and bool(name.strip()) and len(name) <= 160


@protocols_bp.post("/auth/register")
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


@protocols_bp.post("/auth/login")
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


@protocols_bp.get("/profile")
@require_auth()
def profile():
    user = g.current_user
    return {
        "id": user.id,
        "username": user.username,
        "email": user.email,
        "role": user.role,
    }, 200


@protocols_bp.post("/exercise-protocols")
@require_auth(admin_only=True)
def create_exercise_protocol():
    payload = _json_object()
    if payload is None or set(payload) - {"name", "description", "usernames"}:
        return {"error": "A valid protocol JSON object is required"}, 400
    if not _valid_name(payload.get("name")):
        return {
            "error": "A non-empty name of at most 160 characters is required"
        }, 400

    description = payload.get("description")
    if description is not None and not isinstance(description, str):
        return {"error": "Description must be a string or null"}, 400
    usernames = payload.get("usernames", [])
    users = _assigned_users(usernames)
    if users is None:
        return {"error": "Usernames must identify existing users"}, 400

    protocol = ExerciseProtocol(
        name=payload["name"].strip(),
        description=description,
        created_by_id=g.current_user.id,
        authorized_users=users,
    )
    db.session.add(protocol)
    db.session.commit()
    return _protocol_json(protocol), 201


@protocols_bp.get("/exercise-protocols")
@require_auth()
def list_exercise_protocols():
    if g.current_user.role == "admin":
        protocols = ExerciseProtocol.query.order_by(ExerciseProtocol.id).all()
    else:
        protocols = sorted(
            g.current_user.accessible_protocols, key=lambda protocol: protocol.id
        )
    return {"exercise_protocols": [_protocol_json(item) for item in protocols]}, 200


@protocols_bp.get("/exercise-protocols/<int:protocol_id>")
@require_auth()
def get_exercise_protocol(protocol_id):
    protocol = db.session.get(ExerciseProtocol, protocol_id)
    if protocol is None:
        return {"error": "Exercise protocol not found"}, 404
    if (
        g.current_user.role != "admin"
        and g.current_user not in protocol.authorized_users
    ):
        return {"error": "Access to this exercise protocol is forbidden"}, 403
    return _protocol_json(protocol), 200


@protocols_bp.put("/exercise-protocols/<int:protocol_id>")
@require_auth(admin_only=True)
def update_exercise_protocol(protocol_id):
    protocol = db.session.get(ExerciseProtocol, protocol_id)
    if protocol is None:
        return {"error": "Exercise protocol not found"}, 404

    payload = _json_object()
    allowed_fields = {"name", "description", "usernames"}
    if (
        payload is None
        or not payload
        or set(payload) - allowed_fields
    ):
        return {"error": "A valid protocol update is required"}, 400

    if "name" in payload:
        if not _valid_name(payload["name"]):
            return {
                "error": "A non-empty name of at most 160 characters is required"
            }, 400
        protocol.name = payload["name"].strip()
    if "description" in payload:
        if payload["description"] is not None and not isinstance(
            payload["description"], str
        ):
            return {"error": "Description must be a string or null"}, 400
        protocol.description = payload["description"]
    if "usernames" in payload:
        users = _assigned_users(payload["usernames"])
        if users is None:
            return {"error": "Usernames must identify existing users"}, 400
        protocol.authorized_users = users

    db.session.commit()
    return _protocol_json(protocol), 200


@protocols_bp.delete("/exercise-protocols/<int:protocol_id>")
@require_auth(admin_only=True)
def delete_exercise_protocol(protocol_id):
    protocol = db.session.get(ExerciseProtocol, protocol_id)
    if protocol is None:
        return {"error": "Exercise protocol not found"}, 404
    db.session.delete(protocol)
    db.session.commit()
    return "", 204
