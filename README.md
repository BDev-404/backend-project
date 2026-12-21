# Protocols API

Protocols is a Flask REST API for user accounts and exercise protocols. It uses
SQLAlchemy for persistence and JWT bearer tokens for authentication.

## Core resource and model relationships

The core resource is an `ExerciseProtocol`, which stores its name,
description, and creating user's ID. A protocol can be assigned to multiple
users through the `protocol_access` association table.
`User.accessible_protocols` and `ExerciseProtocol.authorized_users` represent
the two sides of that many-to-many relationship.

`User` stores a unique username, email, password hash, role, and a
`created_at` timestamp defaulted from the UTC clock. New registrations receive
the `user` role. The timestamp is stored in the model but is not currently
included in user API responses. Existing databases will need a migration for
this new column; `db.create_all()` does not alter existing tables.

## Requirements

- Python 3.11 or later
- The packages listed in `requirements.txt`

## Setup

Create and activate a virtual environment, then install the Python
dependencies:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

On macOS or Linux:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Copy `.env.example` to `.env` and set a unique `JWT_SECRET` before starting the
application:

```powershell
Copy-Item .env.example .env
python -c "import secrets; print(secrets.token_hex(32))"
```

Put the generated value in `.env` as `JWT_SECRET`. Keep `.env` and production
secrets out of source control.

## Configuration

The application factory accepts `development`, `testing`, or `production` as
its configuration name.

Set all three `ADMIN_*` values to create an administrator when the application
starts. Set none of them to disable bootstrap. Partial or conflicting
configuration fails rather than silently creating a different account.
Public registration always creates a regular user.

The `testing` configuration uses `sqlite:///test_protocols.db` by default.
Tests can override settings with the factory's `test_config` argument.
Production startup requires both `DATABASE_URL` and `JWT_SECRET`.

## Database migrations

The migration history contains:

- `41542566f17e`, the baseline schema for `users`, `exercise_protocols`, and
  `protocol_access`.
- `373df372a0fb`, which adds `User.created_at`, backfills existing users, and
  then enforces `NOT NULL`.

On a fresh database, apply both revisions:

```sh
python -m flask --app "app:create_app('development')" db upgrade
```

For a database created before migrations, verify that its schema matches the
baseline before stamping it. A database with the verified baseline schema can
be marked as having the baseline applied, then upgraded:

```sh
python -m flask --app "app:create_app('development')" db stamp 41542566f17e
python -m flask --app "app:create_app('development')" db upgrade
```

Do not stamp a database whose schema differs from the baseline; create a
data-preserving migration for that schema instead. Back up databases before
applying schema changes. After changing models, generate and review a
migration, then apply it:

```sh
python -m flask --app "app:create_app('development')" db migrate -m "Describe the schema change"
python -m flask --app "app:create_app('development')" db upgrade
```

Review generated revisions because autogeneration may require manual edits.

## Run with Docker Compose

Copy `.env.example` to `.env` and replace the placeholder values, including
`POSTGRES_PASSWORD` and `JWT_SECRET`. The app's `DATABASE_URL` must use the
Compose service hostname `db`, not `localhost`. The optional `ADMIN_*` values
must all be set to bootstrap an administrator.

Build and start PostgreSQL and the web service:

```sh
docker compose up -d --build
docker compose ps
```

Apply migrations inside the production-configured web container:

```sh
docker compose exec web flask --app "app:create_app('production')" db upgrade
```

If `ADMIN_*` values are set, restart `web` after the initial migration so the
app factory can bootstrap the administrator against the newly created schema:

```sh
docker compose restart web
```

The web service listens on port `8000` by default; set `PORT` to use another
port. Check the service with `http://127.0.0.1:8000/health`.

PostgreSQL data is stored in the named `postgres_data` volume. A normal
`docker compose down` followed by `docker compose up -d` preserves it. Do not
add `-v` to `docker compose down` unless you intend to delete the database
volume and its data.

## Run and test

With the virtual environment active and `.env` configured, start the
development server:

```sh
python -m flask --app "app:create_app('development')" run --debug
```

The API is available at `http://127.0.0.1:5000/`. The application factory
initializes the database and migration extensions and registers the Protocols
blueprint; it does not create tables. Apply database migrations before
starting against a fresh development or production database. Tests create
their schema explicitly in the test fixture.

Run the test suite from the project root:

```sh
python -m unittest discover -s tests -v
```

## Authentication

Register with `POST /auth/register`, then sign in with `POST /auth/login`.
Login returns an access token. Send it on protected routes using:

```http
Authorization: Bearer <access_token>
```

Tokens are signed with HS256 and expire after `JWT_ACCESS_TOKEN_SECONDS`.
Passwords are stored as password hashes. Do not expose the JWT secret or use a
development secret in production.

## API

All request and response bodies use JSON unless noted otherwise. Error
responses use an `error` field.

| Method | Path | Access | Description |
|---|---|---|---|
| `GET` | `/` | Public | Health-style response identifying the API |
| `GET` | `/health` | Public | Return service health status |
| `POST` | `/auth/register` | Public | Create a regular user |
| `POST` | `/auth/login` | Public | Verify credentials and issue a bearer token |
| `GET` | `/profile` | Authenticated | Return the current user's profile |
| `POST` | `/exercise-protocols` | Administrator | Create a protocol |
| `GET` | `/exercise-protocols` | Authenticated | List the caller's created protocols, paginated |
| `GET` | `/exercise-protocols/<id>` | Authenticated | Read a protocol the user may access |
| `PUT` | `/exercise-protocols/<id>` | Creating administrator | Update protocol fields and assignments |
| `DELETE` | `/exercise-protocols/<id>` | Creating administrator | Delete a protocol |

Identity and profile endpoints (`/auth/register`, `/auth/login`, `/profile`,
and `/health`) are registered by `auth_bp`. Exercise-protocol endpoints are
registered by `protocols_bp`.

### Example requests

Root response:

```json
{
  "message": "Protocols API"
}
```

Register a user:

```http
POST /auth/register
Content-Type: application/json

{
  "username": "alex",
  "email": "alex@example.com",
  "password": "choose-a-strong-password"
}
```

Log in:

```http
POST /auth/login
Content-Type: application/json

{
  "username": "alex",
  "password": "choose-a-strong-password"
}
```

Successful login returns `access_token`, `token_type` (`Bearer`), and
`expires_in`.

Create a protocol as an administrator:

```http
POST /exercise-protocols
Authorization: Bearer <admin_access_token>
Content-Type: application/json

{
  "name": "Knee strength",
  "description": "Progressive strengthening exercises"
}
```

`description` is optional when creating a protocol. Updating a protocol accepts
one or more of `name`, `description`, and `usernames`; `usernames` must be an
array of existing usernames.

List a page of the authenticated user's created protocols:

```http
GET /exercise-protocols?page=2&per_page=20
Authorization: Bearer <access_token>
```

The `page` parameter defaults to `1`; `per_page` defaults to `10` and must be
between `1` and `50`. Results are ordered by protocol ID ascending. The response
includes the existing `exercise_protocols` array plus `page`, `per_page`,
`total`, and `pages` metadata.

### Authorization and status codes

- Missing, invalid, or expired bearer tokens return `401`.
- Authenticated users without administrator privileges receive `403` for
  administrator-only changes.
- The collection lists protocols created by the caller. Reading an individual
  protocol is allowed for administrators and users assigned to it.
- Updates and deletes require an administrator who created the protocol.
- Invalid request bodies, unexpected fields, and invalid pagination parameters
  return `400`; unauthorized access returns `403`; unknown protocol IDs return
  `404`.
- Registration returns `201` when successful. Protocol creation returns `201`,
  updates return `200`, and deletion returns `204` with an empty body.

## Environment-variable reference

The application loads variables from `.env` when present. Copy
`.env.example` to `.env` and replace blank secret and administrator values
before using those features.

| Variable | Purpose | Default / behavior |
|---|---|---|
| `DATABASE_URL` | SQLAlchemy database URL | Development defaults to `sqlite:///dev.db`; production requires a value. Testing uses `sqlite:///test_protocols.db` regardless of this variable. |
| `JWT_SECRET` | Signs and verifies HS256 access tokens | Required by the app factory; set a strong, unique secret. |
| `JWT_ACCESS_TOKEN_SECONDS` | Access-token lifetime, in seconds | `3600` |
| `DEBUG` | Flask debug setting | `true` by default in development and testing; `false` otherwise. Accepts `1`, `true`, `yes`, `on`, `0`, `false`, `no`, or `off`, case-insensitively. |
| `ADMIN_USERNAME` | Username for the optional bootstrap administrator | Optional; must be set together with `ADMIN_EMAIL` and `ADMIN_PASSWORD`. |
| `ADMIN_EMAIL` | Email for the optional bootstrap administrator | Optional; must be set together with `ADMIN_USERNAME` and `ADMIN_PASSWORD`. |
| `ADMIN_PASSWORD` | Password for the optional bootstrap administrator | Optional; must be set together with `ADMIN_USERNAME` and `ADMIN_EMAIL`. |
| `MIGRATIONS_DIR` | Flask-Migrate scripts directory | Defaults to `migrations` and is passed to Flask-Migrate by the application factory. |

Production startup requires `DATABASE_URL` and `JWT_SECRET`. Do not commit
`.env` or use development secrets in production.

## Migration status and process

The working tree contains two uncommitted Alembic revisions:

- `41542566f17e` is a baseline for `users`, `exercise_protocols`, and
  `protocol_access`, before `User.created_at` was added.
- `373df372a0fb` adds `User.created_at` and backfills existing rows before
  enforcing `NOT NULL`.

The app factory does not create tables; Alembic manages the application
schema. Tests create tables explicitly for their isolated database.

On a fresh database, apply both revisions with:

```sh
python -m flask --app "app:create_app('development')" db upgrade
```

For a database already created before migrations, verify its schema matches
the baseline first. The configured SQLite database currently has the three
baseline tables without `users.created_at`, and its `alembic_version` table is
empty. For that verified schema, mark the baseline as applied and run the
timestamp migration:

```sh
python -m flask --app "app:create_app('development')" db stamp 41542566f17e
python -m flask --app "app:create_app('development')" db upgrade
```

Do not stamp a database whose schema differs from the baseline; create a
data-preserving migration for that schema instead. Back up databases before
applying schema changes.

After future model changes, generate and review a revision with:

```sh
python -m flask --app "app:create_app('development')" db migrate -m "Describe the schema change"
```

Inspect the generated migration, then apply it with `db upgrade`. Back up
existing databases before schema changes.
