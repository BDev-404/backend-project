from flask import Blueprint, g, request

from .auth import require_auth
from .extensions import db
from .models import ExerciseProtocol, User

protocols_bp = Blueprint("protocols", __name__)


@protocols_bp.get("/")
def index():
    return {"message": "Protocols API"}


def _protocol_json(protocol):
    return {
        "id": protocol.id,
        "name": protocol.name,
        "description": protocol.description,
    }


def _validate_protocol_payload(
    *,
    allowed_fields,
    required_fields=(),
    allow_empty_body=False,
    require_nonempty=False,
):
    body = request.get_data(cache=True)
    if not body:
        if allow_empty_body:
            return {}, None
        return None, {"error": "A JSON object is required"}

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return None, {"error": "A JSON object is required"}

    unexpected_fields = sorted(set(payload) - set(allowed_fields))
    if unexpected_fields:
        return None, {"error": f"unexpected field: {unexpected_fields[0]}"}

    missing_fields = sorted(set(required_fields) - set(payload))
    if missing_fields:
        return None, {"error": f"{missing_fields[0]} is required"}
    if require_nonempty and not payload:
        return None, {"error": "at least one update field is required"}

    validated = dict(payload)
    if "name" in validated:
        name = validated["name"]
        if not isinstance(name, str) or not name.strip() or len(name) > 160:
            return None, {
                "error": "name must be a non-empty string of at most 160 characters"
            }
        validated["name"] = name.strip()

    if "description" in validated:
        description = validated["description"]
        if description is not None and not isinstance(description, str):
            return None, {"error": "description must be a string or null"}

    if "usernames" in validated:
        usernames = validated["usernames"]
        if not isinstance(usernames, list) or any(
            not isinstance(username, str) or not username.strip()
            for username in usernames
        ):
            return None, {
                "error": "usernames must be a list of non-empty strings"
            }

        normalized_usernames = {username.strip() for username in usernames}
        users = User.query.filter(
            User.username.in_(normalized_usernames)
        ).all()
        if len(users) != len(normalized_usernames):
            return None, {"error": "usernames must identify existing users"}
        validated["authorized_users"] = users

    return validated, None


def _pagination_params():
    page_values = request.args.getlist("page")
    per_page_values = request.args.getlist("per_page")
    if len(page_values) > 1:
        return None, {"error": "page must be provided once"}
    if len(per_page_values) > 1:
        return None, {"error": "per_page must be provided once"}

    try:
        page = int(page_values[0]) if page_values else 1
    except ValueError:
        return None, {"error": "page must be a positive integer"}
    if page < 1:
        return None, {"error": "page must be a positive integer"}

    try:
        per_page = int(per_page_values[0]) if per_page_values else 10
    except ValueError:
        return None, {"error": "per_page must be an integer from 1 to 50"}
    if not 1 <= per_page <= 50:
        return None, {"error": "per_page must be an integer from 1 to 50"}

    return (page, per_page), None


@protocols_bp.post("/exercise-protocols")
@require_auth(admin_only=True)
def create_exercise_protocol():
    payload, error = _validate_protocol_payload(
        allowed_fields={"name", "description"},
        required_fields={"name"},
    )
    if error:
        return error, 400

    protocol = ExerciseProtocol(
        name=payload["name"],
        description=payload.get("description"),
        created_by_id=g.current_user.id,
    )
    db.session.add(protocol)
    db.session.commit()
    return _protocol_json(protocol), 201


@protocols_bp.get("/exercise-protocols")
@require_auth()
def list_exercise_protocols():
    _, error = _validate_protocol_payload(
        allowed_fields=set(),
        allow_empty_body=True,
    )
    if error:
        return error, 400

    pagination, error = _pagination_params()
    if error:
        return error, 400
    page, per_page = pagination

    query = ExerciseProtocol.query.filter_by(
        created_by_id=g.current_user.id
    )
    total = query.count()
    pages = (total + per_page - 1) // per_page
    if page > pages:
        protocols = []
    else:
        protocols = (
            query.order_by(ExerciseProtocol.id.asc())
            .offset((page - 1) * per_page)
            .limit(per_page)
            .all()
        )
    return {
        "exercise_protocols": [_protocol_json(item) for item in protocols],
        "page": page,
        "per_page": per_page,
        "total": total,
        "pages": pages,
    }, 200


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

    _, error = _validate_protocol_payload(
        allowed_fields=set(),
        allow_empty_body=True,
    )
    if error:
        return error, 400
    return _protocol_json(protocol), 200


@protocols_bp.put("/exercise-protocols/<int:protocol_id>")
@require_auth(admin_only=True)
def update_exercise_protocol(protocol_id):
    protocol = db.session.get(ExerciseProtocol, protocol_id)
    if protocol is None:
        return {"error": "Exercise protocol not found"}, 404
    if protocol.created_by_id != g.current_user.id:
        return {"error": "Access to this exercise protocol is forbidden"}, 403

    payload, error = _validate_protocol_payload(
        allowed_fields={"name", "description", "usernames"},
        require_nonempty=True,
    )
    if error:
        return error, 400

    if "name" in payload:
        protocol.name = payload["name"]
    if "description" in payload:
        protocol.description = payload["description"]
    if "usernames" in payload:
        protocol.authorized_users = payload["authorized_users"]

    db.session.commit()
    return _protocol_json(protocol), 200


@protocols_bp.delete("/exercise-protocols/<int:protocol_id>")
@require_auth(admin_only=True)
def delete_exercise_protocol(protocol_id):
    protocol = db.session.get(ExerciseProtocol, protocol_id)
    if protocol is None:
        return {"error": "Exercise protocol not found"}, 404
    if protocol.created_by_id != g.current_user.id:
        return {"error": "Access to this exercise protocol is forbidden"}, 403

    _, error = _validate_protocol_payload(
        allowed_fields=set(),
        allow_empty_body=True,
    )
    if error:
        return error, 400

    db.session.delete(protocol)
    db.session.commit()
    return "", 204
