from flask import Flask
from sqlalchemy import inspect, or_

from .config import DevelopmentConfig, ProductionConfig, TestingConfig
from .extensions import db, migrate
from .models import User
from .auth_routes import auth_bp
from .routes import protocols_bp


def create_app(config_name, test_config=None):
    if config_name == "development":
        config_class = DevelopmentConfig
    elif config_name == "testing":
        config_class = TestingConfig
    elif config_name == "production":
        config_class = ProductionConfig
        if not config_class.DATABASE_URL:
            raise RuntimeError("DATABASE_URL must be configured for production")
        if not config_class.JWT_SECRET:
            raise RuntimeError("JWT_SECRET must be configured for production")
    else:
        raise ValueError(f"Unknown configuration: {config_name}")

    app = Flask(__name__)
    app.config.from_object(config_class)
    if test_config:
        app.config.update(test_config)

    if not app.config["JWT_SECRET"]:
        raise RuntimeError("JWT_SECRET must be configured")

    db.init_app(app)
    migrate.init_app(app, db, directory=app.config["MIGRATIONS_DIR"])
    app.register_blueprint(auth_bp)
    app.register_blueprint(protocols_bp)

    with app.app_context():
        inspector = inspect(db.engine)
        if inspector.has_table(User.__tablename__):
            user_columns = {
                column["name"]
                for column in inspector.get_columns(User.__tablename__)
            }
            required_columns = {
                "id",
                "username",
                "email",
                "password_hash",
                "created_at",
                "role",
            }
            if required_columns.issubset(user_columns):
                _bootstrap_admin(app.config)

    return app


def _bootstrap_admin(config):
    values = (
        config["ADMIN_USERNAME"],
        config["ADMIN_EMAIL"],
        config["ADMIN_PASSWORD"],
    )
    if not any(values):
        return
    if not all(isinstance(value, str) and value.strip() for value in values):
        raise RuntimeError(
            "ADMIN_USERNAME, ADMIN_EMAIL, and ADMIN_PASSWORD must all be set"
        )

    username, email, password = values
    username = username.strip()
    email = email.strip().lower()
    existing = User.query.filter(
        or_(User.username == username, User.email == email)
    ).first()
    if existing is not None:
        if (
            existing.username != username
            or existing.email != email
            or not existing.check_password(password)
        ):
            raise RuntimeError(
                "Bootstrap admin conflicts with an existing user account"
            )
        if existing.role != "admin":
            existing.role = "admin"
            db.session.commit()
        return

    admin = User(username=username, email=email, role="admin")
    admin.set_password(password)
    db.session.add(admin)
    db.session.commit()
