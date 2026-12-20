from datetime import datetime, timedelta, timezone
from functools import wraps

import jwt
from flask import current_app, g, request

from .extensions import db
from .models import User


def create_access_token(user):
    now = datetime.now(timezone.utc)
    expires_in = current_app.config["JWT_ACCESS_TOKEN_SECONDS"]
    return jwt.encode(
        {
            "sub": str(user.id),
            "role": user.role,
            "iat": now,
            "exp": now + timedelta(seconds=expires_in),
        },
        current_app.config["JWT_SECRET"],
        algorithm="HS256",
    )
###

def require_auth(admin_only=False):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            authorization = request.headers.get("Authorization", "").split()
            if (
                len(authorization) != 2
                or authorization[0].lower() != "bearer"
            ):
                return {"error": "Authentication required"}, 401

            try:
                claims = jwt.decode(
                    authorization[1],
                    current_app.config["JWT_SECRET"],
                    algorithms=["HS256"],
                    options={"require": ["exp", "sub"]},
                )
                user_id = int(claims["sub"])
            except (jwt.InvalidTokenError, TypeError, ValueError):
                return {"error": "Invalid or expired token"}, 401

            user = db.session.get(User, user_id)
            if user is None:
                return {"error": "Invalid or expired token"}, 401
            if admin_only and user.role != "admin":
                return {"error": "Administrator access required"}, 403

            g.current_user = user
            return view(*args, **kwargs)

        return wrapped

    return decorator
