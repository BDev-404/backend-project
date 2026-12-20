import unittest
from datetime import datetime
from unittest.mock import patch

import jwt
from sqlalchemy import inspect

from app import create_app
from app.config import ProductionConfig
from app.extensions import db
from app.models import ExerciseProtocol, User


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app(
            "testing",
            {
                "TESTING": True,
                "SQLALCHEMY_DATABASE_URI": "sqlite://",
                "JWT_SECRET": "test-secret-key-with-at-least-thirty-two-bytes",
                "ADMIN_USERNAME": "admin",
                "ADMIN_EMAIL": "admin@example.com",
                "ADMIN_PASSWORD": "admin-password",
            },
        )
        with self.app.app_context():
            db.create_all()
            admin = User(
                username="admin",
                email="admin@example.com",
                role="admin",
            )
            admin.set_password("admin-password")
            db.session.add(admin)
            db.session.commit()
        self.client = self.app.test_client()
        self.admin_headers = self._authorization("admin", "admin-password")

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.drop_all()
            db.engine.dispose()

    def _register(self, username, email=None):
        return self.client.post(
            "/auth/register",
            json={
                "username": username,
                "email": email or f"{username}@example.com",
                "password": "user-password",
            },
        )

    def _authorization(self, username, password):
        response = self.client.post(
            "/auth/login", json={"username": username, "password": password}
        )
        self.assertEqual(response.status_code, 200)
        return {"Authorization": f"Bearer {response.get_json()['access_token']}"}

    def test_factory_and_index_route(self):
        self.assertEqual(self.app.config["SQLALCHEMY_DATABASE_URI"], "sqlite://")
        self.assertEqual(
            self.app.config["JWT_SECRET"],
            "test-secret-key-with-at-least-thirty-two-bytes",
        )
        self.assertIn("sqlalchemy", self.app.extensions)
        self.assertIn("migrate", self.app.extensions)
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {"message": "Protocols API"})

    def test_auth_routes_are_registered_on_auth_blueprint(self):
        self.assertIn("auth", self.app.blueprints)
        self.assertIn("protocols", self.app.blueprints)
        route_endpoints = {
            rule.rule: rule.endpoint for rule in self.app.url_map.iter_rules()
        }
        self.assertEqual(route_endpoints["/health"], "auth.health")
        self.assertEqual(route_endpoints["/auth/register"], "auth.register")
        self.assertEqual(route_endpoints["/auth/login"], "auth.login")
        self.assertEqual(route_endpoints["/profile"], "auth.profile")
        self.assertEqual(
            route_endpoints["/exercise-protocols"],
            "protocols.list_exercise_protocols",
        )
        self.assertEqual(
            self.client.get("/health").get_json(),
            {"status": "healthy"},
        )

    def test_user_registration_sets_created_at(self):
        response = self._register("timestamped")
        self.assertEqual(response.status_code, 201)

        with self.app.app_context():
            user = db.session.get(User, response.get_json()["id"])
            self.assertIsNotNone(user)
            self.assertIsInstance(user.created_at, datetime)

    def test_exercise_protocol_creator_relationship(self):
        response = self.client.post(
            "/exercise-protocols",
            headers=self.admin_headers,
            json={"name": "Creator relationship"},
        )
        self.assertEqual(response.status_code, 201)

        with self.app.app_context():
            protocol = db.session.get(
                ExerciseProtocol, response.get_json()["id"]
            )
            creator = db.session.get(User, 1)
            self.assertIs(protocol.creator, creator)
            self.assertIn(protocol, creator.created_protocols)

    def test_development_factory_leaves_schema_to_migrations(self):
        app = create_app(
            "development",
            {
                "SQLALCHEMY_DATABASE_URI": "sqlite://",
                "JWT_SECRET": "development-test-secret",
                "ADMIN_USERNAME": None,
                "ADMIN_EMAIL": None,
                "ADMIN_PASSWORD": None,
            },
        )
        try:
            with app.app_context():
                self.assertFalse(inspect(db.engine).has_table("users"))
        finally:
            with app.app_context():
                db.engine.dispose()

    def test_production_requires_database_url(self):
        with (
            patch.object(ProductionConfig, "DATABASE_URL", None),
            patch.object(ProductionConfig, "SQLALCHEMY_DATABASE_URI", None),
            patch.object(
                ProductionConfig, "JWT_SECRET", "production-test-secret"
            ),
        ):
            with self.assertRaisesRegex(RuntimeError, "DATABASE_URL"):
                create_app("production")

    def test_production_uses_environment_database_and_secret(self):
        with (
            patch.object(ProductionConfig, "DATABASE_URL", "sqlite://"),
            patch.object(ProductionConfig, "SQLALCHEMY_DATABASE_URI", "sqlite://"),
            patch.object(
                ProductionConfig,
                "JWT_SECRET",
                "production-test-secret-with-at-least-thirty-two-bytes",
            ),
        ):
            app = create_app(
                "production",
                {
                    "ADMIN_USERNAME": None,
                    "ADMIN_EMAIL": None,
                    "ADMIN_PASSWORD": None,
                },
            )
        try:
            self.assertEqual(app.config["SQLALCHEMY_DATABASE_URI"], "sqlite://")
            self.assertEqual(
                app.config["JWT_SECRET"],
                "production-test-secret-with-at-least-thirty-two-bytes",
            )
        finally:
            with app.app_context():
                db.session.remove()
                db.drop_all()
                db.engine.dispose()

    def test_registration_login_and_profile(self):
        self.assertEqual(self._register("reader").status_code, 201)
        duplicate_username = self._register("reader")
        self.assertEqual(duplicate_username.status_code, 409)
        self.assertEqual(
            duplicate_username.get_json(),
            {"error": "Username or email is already registered"},
        )
        duplicate_email = self._register("another-reader", "reader@example.com")
        self.assertEqual(duplicate_email.status_code, 409)

        missing_fields = self.client.post("/auth/register", json={})
        self.assertEqual(missing_fields.status_code, 400)
        self.assertEqual(
            missing_fields.get_json(),
            {"error": "Valid username, email, and password are required"},
        )
        self.assertEqual(
            self.client.post(
                "/auth/login", json={"username": "reader", "password": "wrong"}
            ).status_code,
            401,
        )
        self.assertEqual(self.client.get("/profile").status_code, 401)

        headers = self._authorization("reader", "user-password")
        response = self.client.get("/profile", headers=headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.get_json()), {"id", "username", "email"})
        self.assertEqual(response.get_json()["username"], "reader")
        self.assertNotIn("password_hash", response.get_json())

    def test_access_token_includes_current_user_role(self):
        self._register("token-role")
        response = self.client.post(
            "/auth/login",
            json={"username": "token-role", "password": "user-password"},
        )
        claims = jwt.decode(
            response.get_json()["access_token"],
            self.app.config["JWT_SECRET"],
            algorithms=["HS256"],
        )
        self.assertEqual(claims["role"], "user")

    def test_admin_authorization_uses_database_role(self):
        self._register("ordinary")
        response = self.client.post(
            "/auth/login",
            json={"username": "ordinary", "password": "user-password"},
        )
        claims = jwt.decode(
            response.get_json()["access_token"],
            self.app.config["JWT_SECRET"],
            algorithms=["HS256"],
        )
        claims["role"] = "admin"
        token_with_admin_claim = jwt.encode(
            claims,
            self.app.config["JWT_SECRET"],
            algorithm="HS256",
        )

        forbidden = self.client.post(
            "/exercise-protocols",
            headers={"Authorization": f"Bearer {token_with_admin_claim}"},
            json={"name": "Must remain forbidden"},
        )
        self.assertEqual(forbidden.status_code, 403)

    def test_registration_measures_email_length_after_normalization(self):
        email = f" {'a' * 249}@x.co "
        self.assertEqual(len(email.strip()), 254)
        response = self._register("normalized-email", email)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.get_json()["email"], email.strip().lower())

    def test_registration_validation_errors_use_error_object(self):
        malformed_json = self.client.post(
            "/auth/register",
            data="{",
            content_type="application/json",
        )
        invalid_type = self.client.post(
            "/auth/register",
            json={
                "username": 42,
                "email": "reader@example.com",
                "password": "user-password",
            },
        )
        too_long_email = self.client.post(
            "/auth/register",
            json={
                "username": "long-email",
                "email": f"{'a' * 250}@x.co",
                "password": "user-password",
            },
        )

        for response in (
            malformed_json,
            invalid_type,
            too_long_email,
        ):
            self.assertEqual(response.status_code, 400)
            self.assertEqual(set(response.get_json()), {"error"})

    def test_protocol_listing_and_item_access(self):
        self._register("assigned")
        self._register("unassigned")
        create_response = self.client.post(
            "/exercise-protocols",
            headers=self.admin_headers,
            json={
                "name": "Knee strength",
                "description": "Progressive strengthening",
            },
        )
        self.assertEqual(create_response.status_code, 201)
        protocol_id = create_response.get_json()["id"]
        self.assertEqual(
            self.client.put(
                f"/exercise-protocols/{protocol_id}",
                headers=self.admin_headers,
                json={"usernames": ["assigned"]},
            ).status_code,
            200,
        )
        with self.app.app_context():
            assigned_user = User.query.filter_by(username="assigned").one()
            assigned_protocol = ExerciseProtocol(
                name="Assigned user's protocol",
                created_by_id=assigned_user.id,
            )
            db.session.add(assigned_protocol)
            db.session.commit()
            assigned_protocol_id = assigned_protocol.id

        assigned_headers = self._authorization("assigned", "user-password")
        unassigned_headers = self._authorization("unassigned", "user-password")
        admin_listed = self.client.get(
            "/exercise-protocols", headers=self.admin_headers
        ).get_json()["exercise_protocols"]
        self.assertEqual([item["id"] for item in admin_listed], [protocol_id])
        listed = self.client.get(
            "/exercise-protocols", headers=assigned_headers
        ).get_json()["exercise_protocols"]
        self.assertEqual([item["id"] for item in listed], [assigned_protocol_id])
        unassigned_listed = self.client.get(
            "/exercise-protocols", headers=unassigned_headers
        ).get_json()["exercise_protocols"]
        self.assertEqual(unassigned_listed, [])
        self.assertEqual(
            self.client.get(
                f"/exercise-protocols/{protocol_id}", headers=assigned_headers
            ).status_code,
            200,
        )
        forbidden_read = self.client.get(
            f"/exercise-protocols/{protocol_id}", headers=unassigned_headers
        )
        self.assertEqual(forbidden_read.status_code, 403)
        self.assertEqual(
            forbidden_read.get_json(),
            {"error": "Access to this exercise protocol is forbidden"},
        )
        self.assertNotIn("id", forbidden_read.get_json())
        self.assertNotIn("name", forbidden_read.get_json())
        self.assertNotIn("description", forbidden_read.get_json())
        self.assertEqual(
            self.client.get(
                f"/exercise-protocols/{assigned_protocol_id + 1}",
                headers=assigned_headers,
            ).status_code,
            404,
        )

    def test_protocol_collection_is_scoped_to_creator(self):
        with self.app.app_context():
            owner_a = User(
                username="owner-a",
                email="owner-a@example.com",
                role="admin",
            )
            owner_a.set_password("owner-a-password")
            owner_b = User(
                username="owner-b",
                email="owner-b@example.com",
                role="admin",
            )
            owner_b.set_password("owner-b-password")
            db.session.add_all([owner_a, owner_b])
            db.session.commit()

        headers_a = self._authorization("owner-a", "owner-a-password")
        headers_b = self._authorization("owner-b", "owner-b-password")
        created_a = self.client.post(
            "/exercise-protocols",
            headers=headers_a,
            json={"name": "Owner A protocol"},
        )
        created_b = self.client.post(
            "/exercise-protocols",
            headers=headers_b,
            json={"name": "Owner B protocol"},
        )
        self.assertEqual(created_a.status_code, 201)
        self.assertEqual(created_b.status_code, 201)

        listed_by_a = self.client.get(
            "/exercise-protocols", headers=headers_a
        ).get_json()["exercise_protocols"]
        self.assertEqual(
            [protocol["id"] for protocol in listed_by_a],
            [created_a.get_json()["id"]],
        )

    def test_protocol_collection_paginates_with_stable_creator_scoped_results(
        self,
    ):
        with self.app.app_context():
            owner_b = User(
                username="page-owner-b",
                email="page-owner-b@example.com",
                role="admin",
            )
            owner_b.set_password("owner-b-password")
            db.session.add(owner_b)
            db.session.commit()

        owner_a_headers = self.admin_headers
        owner_b_headers = self._authorization(
            "page-owner-b", "owner-b-password"
        )
        owner_a_ids = []
        for name in ("Page A", "Page B", "Page C"):
            created = self.client.post(
                "/exercise-protocols",
                headers=owner_a_headers,
                json={"name": name},
            )
            self.assertEqual(created.status_code, 201)
            owner_a_ids.append(created.get_json()["id"])

        owner_b_created = self.client.post(
            "/exercise-protocols",
            headers=owner_b_headers,
            json={"name": "Other owner's protocol"},
        )
        self.assertEqual(owner_b_created.status_code, 201)

        first_page = self.client.get(
            "/exercise-protocols?page=1&per_page=2",
            headers=owner_a_headers,
        )
        self.assertEqual(first_page.status_code, 200)
        self.assertEqual(
            [item["id"] for item in first_page.get_json()["exercise_protocols"]],
            owner_a_ids[:2],
        )
        self.assertEqual(
            {
                key: first_page.get_json()[key]
                for key in ("page", "per_page", "total", "pages")
            },
            {"page": 1, "per_page": 2, "total": 3, "pages": 2},
        )

        second_page = self.client.get(
            "/exercise-protocols?page=2&per_page=2",
            headers=owner_a_headers,
        )
        self.assertEqual(second_page.status_code, 200)
        self.assertEqual(
            [item["id"] for item in second_page.get_json()["exercise_protocols"]],
            owner_a_ids[2:],
        )
        self.assertEqual(
            {
                key: second_page.get_json()[key]
                for key in ("page", "per_page", "total", "pages")
            },
            {"page": 2, "per_page": 2, "total": 3, "pages": 2},
        )

        default_page = self.client.get(
            "/exercise-protocols", headers=owner_a_headers
        ).get_json()
        self.assertEqual(default_page["page"], 1)
        self.assertEqual(default_page["per_page"], 10)

        maximum_page_size = self.client.get(
            "/exercise-protocols?per_page=50",
            headers=owner_a_headers,
        )
        self.assertEqual(maximum_page_size.status_code, 200)
        self.assertEqual(maximum_page_size.get_json()["per_page"], 50)
        self.assertEqual(
            len(maximum_page_size.get_json()["exercise_protocols"]), 3
        )

        empty_page = self.client.get(
            "/exercise-protocols?page=3&per_page=2",
            headers=owner_a_headers,
        )
        self.assertEqual(empty_page.status_code, 200)
        self.assertEqual(empty_page.get_json()["exercise_protocols"], [])
        self.assertEqual(empty_page.get_json()["pages"], 2)

        too_many = self.client.get(
            "/exercise-protocols?per_page=51",
            headers=owner_a_headers,
        )
        self.assertEqual(too_many.status_code, 400)
        self.assertEqual(
            too_many.get_json(),
            {"error": "per_page must be an integer from 1 to 50"},
        )
        invalid_page = self.client.get(
            "/exercise-protocols?page=0",
            headers=owner_a_headers,
        )
        self.assertEqual(invalid_page.status_code, 400)
        self.assertEqual(
            invalid_page.get_json(),
            {"error": "page must be a positive integer"},
        )

    def test_protocol_update_and_delete_require_creator(self):
        with self.app.app_context():
            owner = User(
                username="protocol-owner",
                email="protocol-owner@example.com",
                role="admin",
            )
            owner.set_password("owner-password")
            other_admin = User(
                username="other-admin",
                email="other-admin@example.com",
                role="admin",
            )
            other_admin.set_password("other-password")
            db.session.add_all([owner, other_admin])
            db.session.commit()

        owner_headers = self._authorization("protocol-owner", "owner-password")
        other_headers = self._authorization("other-admin", "other-password")
        created = self.client.post(
            "/exercise-protocols",
            headers=owner_headers,
            json={"name": "Owner's protocol"},
        )
        self.assertEqual(created.status_code, 201)
        protocol_id = created.get_json()["id"]
        path = f"/exercise-protocols/{protocol_id}"

        owner_update = self.client.put(
            path,
            headers=owner_headers,
            json={"name": "Updated by owner"},
        )
        self.assertEqual(owner_update.status_code, 200)

        rejected_update = self.client.put(
            path,
            headers=other_headers,
            json={"name": "Updated by another admin"},
        )
        self.assertEqual(rejected_update.status_code, 403)
        self.assertEqual(
            rejected_update.get_json(),
            {"error": "Access to this exercise protocol is forbidden"},
        )
        with self.app.app_context():
            protocol = db.session.get(ExerciseProtocol, protocol_id)
            self.assertIsNotNone(protocol)
            self.assertEqual(protocol.name, "Updated by owner")

        rejected_delete = self.client.delete(path, headers=other_headers)
        self.assertEqual(rejected_delete.status_code, 403)
        self.assertEqual(
            rejected_delete.get_json(),
            {"error": "Access to this exercise protocol is forbidden"},
        )
        self.assertEqual(
            self.client.get(path, headers=owner_headers).status_code, 200
        )
        self.assertEqual(
            self.client.delete(path, headers=owner_headers).status_code, 204
        )

    def test_protocol_payload_validation_is_field_specific_and_consistent(self):
        path = "/exercise-protocols"

        missing_name = self.client.post(
            path,
            headers=self.admin_headers,
            json={"description": "A description"},
        )
        self.assertEqual(missing_name.status_code, 400)
        self.assertEqual(missing_name.get_json(), {"error": "name is required"})

        invalid_description = self.client.post(
            path,
            headers=self.admin_headers,
            json={"name": "Routine", "description": 42},
        )
        self.assertEqual(invalid_description.status_code, 400)
        self.assertEqual(
            invalid_description.get_json(),
            {"error": "description must be a string or null"},
        )

        unexpected_create_field = self.client.post(
            path,
            headers=self.admin_headers,
            json={"name": "Routine", "usernames": []},
        )
        self.assertEqual(unexpected_create_field.status_code, 400)
        self.assertEqual(
            unexpected_create_field.get_json(),
            {"error": "unexpected field: usernames"},
        )

        created = self.client.post(
            path,
            headers=self.admin_headers,
            json={"name": "Routine"},
        )
        self.assertEqual(created.status_code, 201)
        protocol_id = created.get_json()["id"]
        item_path = f"{path}/{protocol_id}"

        invalid_usernames = self.client.put(
            item_path,
            headers=self.admin_headers,
            json={"usernames": "not-a-list"},
        )
        self.assertEqual(invalid_usernames.status_code, 400)
        self.assertEqual(
            invalid_usernames.get_json(),
            {"error": "usernames must be a list of non-empty strings"},
        )

        missing_usernames = self.client.put(
            item_path,
            headers=self.admin_headers,
            json={"usernames": ["unknown-user"]},
        )
        self.assertEqual(missing_usernames.status_code, 400)
        self.assertEqual(
            missing_usernames.get_json(),
            {"error": "usernames must identify existing users"},
        )

        unexpected_fields = (
            (
                self.client.get(
                    path, headers=self.admin_headers, json={"name": "ignored"}
                ),
                {"error": "unexpected field: name"},
            ),
            (
                self.client.get(
                    item_path,
                    headers=self.admin_headers,
                    json={"name": "ignored"},
                ),
                {"error": "unexpected field: name"},
            ),
            (
                self.client.put(
                    item_path,
                    headers=self.admin_headers,
                    json={"created_by_id": 1},
                ),
                {"error": "unexpected field: created_by_id"},
            ),
            (
                self.client.delete(
                    item_path,
                    headers=self.admin_headers,
                    json={"name": "ignored"},
                ),
                {"error": "unexpected field: name"},
            ),
        )
        for response, expected_error in unexpected_fields:
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.get_json(), expected_error)

        missing_protocol = self.client.put(
            f"{path}/{protocol_id + 1}",
            headers=self.admin_headers,
            json={"description": 42},
        )
        self.assertEqual(missing_protocol.status_code, 404)
        self.assertEqual(
            missing_protocol.get_json(),
            {"error": "Exercise protocol not found"},
        )

        unchanged = self.client.get(item_path, headers=self.admin_headers)
        self.assertEqual(unchanged.status_code, 200)
        self.assertEqual(unchanged.get_json()["name"], "Routine")

    def test_admin_only_protocol_mutations(self):
        self._register("reader")
        reader_headers = self._authorization("reader", "user-password")
        path = "/exercise-protocols"

        self.assertEqual(
            self.client.post(path, json={"name": "Routine"}).status_code, 401
        )
        self.assertEqual(
            self.client.post(
                path, headers=reader_headers, json={"name": "Routine"}
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                path,
                headers=self.admin_headers,
                json={"name": "Routine", "usernames": ["reader"]},
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.post(
                path,
                headers=self.admin_headers,
                json={"name": "Routine", "created_by_id": 1},
            ).status_code,
            400,
        )

        created = self.client.post(
            path,
            headers=self.admin_headers,
            json={"name": "Routine"},
        )
        self.assertEqual(created.status_code, 201)
        protocol_id = created.get_json()["id"]
        item_path = f"{path}/{protocol_id}"

        updated = self.client.put(
            item_path,
            headers=self.admin_headers,
            json={"name": "Updated routine", "description": "New details"},
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.get_json()["name"], "Updated routine")
        self.assertEqual(
            self.client.put(
                item_path, headers=self.admin_headers, json={"name": ""}
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.put(
                item_path, headers=reader_headers, json={"name": "No"}
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.put(
                f"{path}/{protocol_id + 1}",
                headers=self.admin_headers,
                json={"name": "Missing"},
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.delete(item_path, headers=reader_headers).status_code,
            403,
        )
        deleted = self.client.delete(item_path, headers=self.admin_headers)
        self.assertEqual(deleted.status_code, 204)
        self.assertEqual(deleted.data, b"")
        self.assertEqual(
            self.client.delete(item_path, headers=self.admin_headers).status_code,
            404,
        )


if __name__ == "__main__":
    unittest.main()
