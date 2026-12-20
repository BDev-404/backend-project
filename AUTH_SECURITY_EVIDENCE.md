# Authentication security evidence

Scope: inspect existing authentication only. No route or feature changes were made for this evidence. HTTP checks used an isolated in-memory SQLite app and test-only account; passwords, token values, and JWT secret are redacted.

## Code inspection

`app/models.py` stores a `password_hash` column, not a plaintext password column:

```python
password_hash = db.Column(db.String(256), nullable=False)

def set_password(self, password):
    self.password_hash = generate_password_hash(password)

def check_password(self, password):
    return check_password_hash(self.password_hash, password)
```

Runtime check after committing the test user to the isolated database:

```text
stored_password_hash_differs_from_plaintext: True
correct_password_check: True
```

`app/routes.py` rejects a missing user or an incorrect password with the same generic 401 response:

```python
user = User.query.filter_by(username=username.strip()).first()
if user is None or not user.check_password(password):
    return {"error": "Invalid username or password"}, 401
```

`app/auth.py` verifies bearer JWTs, resolves the subject to a database user, and checks the database role for administrator-only routes. The token's `role` claim is not used for authorization.

The existing `test_registration_login_and_profile` test checks that an incorrect password returns 401. The current test suite result was:

```text
Ran 12 tests
OK
```

## Redacted curl transcripts

Wrong-password login attempt:

```text
curl.exe -i -sS -X POST http://127.0.0.1:5057/auth/login -H "Content-Type: application/json" --data-raw '{"username":"audit-user","password":"<redacted>"}'
HTTP/1.1 401 UNAUTHORIZED
Server: Werkzeug/3.1.8 Python/3.14.7
Date: Sun, 20 Dec 2026 07:36:04 GMT
Content-Type: application/json
Content-Length: 46
Connection: close

{
  "error": "Invalid username or password"
}
```

Tampered bearer-token attempt:

```text
curl.exe -i -sS -H "Authorization: Bearer <redacted-tampered-token>" http://127.0.0.1:5057/profile
HTTP/1.1 401 UNAUTHORIZED
Server: Werkzeug/3.1.8 Python/3.14.7
Date: Sun, 20 Dec 2026 07:36:04 GMT
Content-Type: application/json
Content-Length: 42
Connection: close

{
  "error": "Invalid or expired token"
}
```

Missing bearer-token attempt:

```text
curl.exe -i -sS http://127.0.0.1:5057/profile
HTTP/1.1 401 UNAUTHORIZED
Server: Werkzeug/3.1.8 Python/3.14.7
Date: Sun, 20 Dec 2026 07:36:04 GMT
Content-Type: application/json
Content-Length: 41
Connection: close

{
  "error": "Authentication required"
}
```

## Focused Git history

- `fc37ac1 Initial Repository` includes the initial auth implementation, user model, routes, and API tests, including wrong-password rejection.
- `0bbbbf8 Add user created timestamp migration` includes the model/migration and related test changes.
- `e42a5ca Implement registration validation` changes `app/routes.py`.
- `fe6ac90 Empty Commit for lesson audit history` contains registration-validation test changes despite its commit subject.

Before creating this artifact, the working tree already had modifications in `app/auth.py`, `app/routes.py`, and `tests/test_api.py`. They are outside this evidence artifact and must remain unstaged for its commit.
