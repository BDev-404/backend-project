from datetime import datetime, timezone

from werkzeug.security import check_password_hash, generate_password_hash

from .extensions import db

protocol_access = db.Table(
    "protocol_access",
    db.Column(
        "protocol_id",
        db.Integer,
        db.ForeignKey("exercise_protocols.id"),
        primary_key=True,
    ),
    db.Column(
        "user_id",
        db.Integer,
        db.ForeignKey("users.id"),
        primary_key=True,
    ),
)


class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(254), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    created_at = db.Column(
        db.TIMESTAMP(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
    role = db.Column(db.String(20), nullable=False, default="user")
    created_protocols = db.relationship(
        "ExerciseProtocol",
        back_populates="creator",
        foreign_keys="ExerciseProtocol.created_by_id",
    )
    accessible_protocols = db.relationship(
        "ExerciseProtocol",
        secondary=protocol_access,
        back_populates="authorized_users",
    )

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class ExerciseProtocol(db.Model):
    __tablename__ = "exercise_protocols"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(160), nullable=False)
    description = db.Column(db.Text)
    created_by_id = db.Column(
        db.Integer, db.ForeignKey("users.id"), nullable=False
    )
    creator = db.relationship(
        "User",
        back_populates="created_protocols",
        foreign_keys=[created_by_id],
    )
    authorized_users = db.relationship(
        "User",
        secondary=protocol_access,
        back_populates="accessible_protocols",
    )
