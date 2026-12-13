# Formspace 3D Viewer

A full-stack starter for browsing and previewing GLB models. The React and
TypeScript frontend uses React Three Fiber; FastAPI handles sign-in and serves
each user's group-specific model library.

## Requirements

- Python 3.10+
- Node.js 20+

## Run locally

1. Install the frontend dependencies and start Vite:

   ```sh
   npm install
   npm run dev
   ```

2. In a second terminal, install the backend and start FastAPI:

   ```sh
   python3 -m venv .venv
   .venv/bin/python -m pip install -r backend/requirements.txt
   cd backend
   ../.venv/bin/python -m uvicorn app.main:app --reload
   ```

   The frontend is at `http://localhost:5173`; the API is at
   `http://localhost:8000`.

3. Create a `.users` file in the project root. Rows may use the full format
   `username,role,usergroup,password_hash` or a reduced provisioning format.
   The role-only row `studio-admin,admin` provisions an administrator without a
   group; optional trailing empty fields are also accepted:

   ```csv
   studio-admin,admin
   alice,viewer,
   ```

   Users may have no group membership. The administrator can set a password
   through Sign up. Passwords must be stored as scrypt hashes, not plaintext.
   Generate one with:

   ```sh
   cd backend
   ../.venv/bin/python -m app.hash_password
   ```

   Add the printed hash to a CSV row, for example:

   ```csv
   alice,viewer,design-team,scrypt$generated-salt$generated-hash
   ```

   Users can only sign up if a row for them is already provisioned with an empty
   password-hash field. Administrators can manage groups, users, and models from
   the Management page. Removing a group clears that group membership from its
   users; removing a model also removes its group links.

4. Put each `.glb` asset in `models/`, then add a symbolic link to it from the
   group folder to make it available to that group. For example:

   ```sh
   mkdir -p groups/design-team
   ln -s ../../models/chair.glb groups/design-team/chair.glb
   ```

   Only links that resolve to `.glb` files inside `models/` are served.

The project root may also contain a `.env` file. Copy `.env.example` and set
`SESSION_SECRET` to a unique random value before deployment. Set
`COOKIE_SECURE=true` when serving over HTTPS. The default development secret
and cookie settings are not suitable for production. The API permits the Vite
development origin by default; configure `CORS_ORIGINS` as a comma-separated
list of trusted origins when deploying the frontend separately.

## Checks

```sh
npm run check
npm run build
cd backend && ../.venv/bin/python -m pytest
```

The API reads `.users`, group links from `groups/`, and model assets from
`models/` in the project root by default. Override the user and group paths with
`USERS_FILE` and `GROUPS_DIR` if needed.
