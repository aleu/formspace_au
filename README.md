# Formspace 3D Viewer

A full-stack starter for browsing and previewing GLB models. The React and
TypeScript frontend uses React Three Fiber; FastAPI handles sign-in and serves
each user's group-specific model library.

## Model workspace

![Model Workspace](frontend/demo/model_ws.png)

## Admin workspace

![Admin Workspace](frontend/demo/admin_ws.png)

## Requirements

- Python 3.10+
- Node.js 20+ with npm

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

3. Create a version 1 JSON `.users` file in the project root:

   ```json
   {
     "version": 1,
     "users": [
       {
         "username": "studio-admin",
         "role": "admin",
         "usergroup": "",
         "password_hash": ""
       },
       {
         "username": "alice",
         "role": "viewer",
         "usergroup": "design-team",
         "password_hash": ""
       }
     ]
   }
   ```

   Users may have no group membership. The administrator can set a password
   through Sign up. Passwords must be stored as scrypt hashes, not plaintext.
   Generate one with:

   ```sh
   cd backend
   ../.venv/bin/python -m app.hash_password
   ```

   Add the printed hash to the user's `password_hash` field, for example:

   ```json
   {
     "username": "alice",
     "role": "viewer",
     "usergroup": "design-team",
     "password_hash": "scrypt$generated-salt$generated-hash"
   }
   ```

   Users can only sign up if a row for them is already provisioned with an empty
   password-hash field. Administrators can manage groups, users, and models from
   the Management page. Removing a group clears that group membership from its
   users; removing a model also removes its group assignments.

4. Create a version 1 `.groups` file in the project root. Group membership is
   stored as model filenames; assets remain regular `.glb` files in `models/`:

   ```json
   {
     "version": 1,
     "groups": [
       { "name": "design-team", "models": ["chair.glb"] }
     ]
   }
   ```

   Only filenames listed for a user's group and backed by a regular asset in
   `models/` are served. Provisioning creates a fresh `.groups` file with an
   empty `demo` group when needed; existing group folders or symlinks are not
   migrated.

For direct/manual backend launches, the app loads the project-root `.env` if it
exists. Set `SESSION_SECRET` to a unique random value and set
`COOKIE_SECURE=true` when serving over HTTPS; the example values are not
production secrets. The API permits the Vite development origin by default;
configure `CORS_ORIGINS` as a comma-separated list of trusted origins when
deploying the frontend separately. The provisioning scripts below use
mode-specific environment files instead. For a manual dev run, use
[`provision/dev/.env.example`](./provision/dev/.env.example) as the template for
the project-root `.env`.

## Provisioning scripts

The scripts under `provision/` keep the existing Vite development workflow
available alongside Nginx/Uvicorn staging and production deployments. They
target native Ubuntu and assume the application is checked out at a path
without spaces. Run them as the account that should own and run the backend;
privileged system changes use `sudo`.

### Shared Ubuntu prerequisites

On a fresh Ubuntu installation, run this once before the development, staging,
or production build/setup steps:

```sh
cd
git clone https://github.com/aleu/formspace_au.git
cd formspace_au
provision/setup_env.sh
```

It installs Node.js 22 with npm, Python 3 with pip and venv support, and the
packages needed to configure the NodeSource repository. The script uses `sudo`
for package installation. The NodeSource repository setup script is downloaded
from NodeSource and run with elevated privileges.

### Development

```sh
provision/dev/build.sh
provision/dev/setup.sh
provision/dev/run.sh
```

Setup creates `.env.dev` from
[`provision/dev/.env.example`](./provision/dev/.env.example) if needed, replaces
the example session secret with a generated secret, and creates `.users`,
`.groups`, and `models/` only when needed. The `.groups` file starts with an
empty `demo` group if it does not already exist. The initial JSON `.users` record
provisions `admin` as an administrator with no password; use Sign up to set it.
The example environment file is copied only when `.env.dev` does not already
exist. For an existing setup, edit `.env.dev` directly. The setup script honors
`USERS_FILE`, `GROUPS_FILE`, and `MODELS_DIR` from that file when creating and
validating the data files and directories.
The run script starts the backend on `127.0.0.1:8000` and Vite on port `5173`.

### Production

First configure a public DNS name so it resolves to the host, then run:

```sh
sudo apt-get update
sudo apt-get install -y nginx certbot python3-certbot-nginx
provision/prod/build.sh
provision/prod/setup.sh --dry-run viewer.example.com
provision/prod/setup.sh viewer.example.com
provision/prod/run.sh
```

The setup dry run checks DNS resolution and validates the rendered Nginx site
configuration without changing system files; it uses `sudo` for the Nginx
syntax check, so it may prompt for your password. Nginx must already be
installed. Actual setup ensures Nginx and Certbot are installed, creates
`.env.prod` with a generated session secret, provisions the production data
under `/var/lib/formspace-prod/`, installs the Nginx site and systemd API
service, and enables Certbot renewal. Production Uvicorn listens
only on `127.0.0.1:8001`; Nginx serves the frontend from `/var/www/formspace`
and proxies `/api/` to it. Only ports 80 and 443 should be forwarded publicly.
Production setup reads `USERS_FILE`, `GROUPS_FILE`, and `MODELS_DIR` from
`.env.prod` when provisioning the data paths. If changing these from their
defaults, update `.env.prod` before running setup. Existing users-file contents
are preserved.

Forward public TCP port 80 to the Nginx host before requesting a certificate.
To test the ACME HTTP challenge without installing a production certificate,
run:

```sh
provision/prod/certify.sh --dry-run viewer.example.com
```

Then request and install the certificate:

```sh
CERTBOT_EMAIL=admin@example.com \
  provision/prod/certify.sh viewer.example.com
```

`CERTBOT_EMAIL` is optional; Certbot prompts for an email if it is omitted.
The certify script tests renewal after installation. Certbot manages the
certificate files and renewal; do not copy private keys into the repository.

### Staging

Staging mirrors the production static-frontend/Nginx/localhost-only API design,
but uses a private local CA instead of a publicly trusted certificate. Setup
detects the Ubuntu host's public IPv4 address by running
`curl -4 -s https://api.ipify.org`:

```sh
provision/staging/build.sh
provision/staging/setup.sh
provision/staging/run.sh
```

The detected address must be reachable from client devices. Setup installs
`mkcert` and `libnss3-tools`, creates and trusts a local CA for the current
Ubuntu user, then issues a certificate valid for `localhost`, `127.0.0.1`, and
the detected address. Re-running setup updates an existing staging
`CORS_ORIGINS` line when the public address has changed. Open `https://localhost`, `https://127.0.0.1`, or
`https://<staging-ip>`. HTTP on port 80 redirects to HTTPS on port 443. Allow
or forward TCP port 443 (and port 80 if the redirect is needed); do not expose
the staging API port 8002.

Only Uvicorn's staging API listens locally, on `127.0.0.1:8002`; Nginx serves
the static frontend from `/var/www/formspace-staging` and proxies `/api/` to
that API. Staging uses a separate systemd service but, by default, shares
`/mnt/formspace_data/` (including `.users`, `.groups`, and model assets) with
production. Configure separate paths in `.env.staging` if staging must use
independent data. The generated certificate and private key are stored under
`/etc/formspace-staging/tls/`. For browsers on other devices, install/trust the public `rootCA.pem` from the path printed by setup; never copy or share
`rootCA-key.pem`.

The mode-specific files `.env.dev`, `.env.prod`, and `.env.staging` are ignored
by Git and have mode `0600`. Each run script selects its environment through
`APP_ENV_FILE` instead of copying a mode-specific file over the project-root
`.env`; this allows dev, staging, and production to run independently. Direct
app launches without `APP_ENV_FILE` continue to load the project-root `.env`.
Development data is separate by default. Nginx serves only built frontends and
does not read the environment files or application data.

The setup dry run cannot verify router forwarding or public reachability; the
Certbot dry run checks the external ACME challenge. If the host is behind
CGNAT, normal inbound port forwarding will not work.

## Checks

```sh
npm run check
npm run build
cd backend && ../.venv/bin/python -m pytest
```

The API reads `.users`, group membership from `.groups`, and model assets from
`models/` in the project root by default. Override these paths with
`USERS_FILE`, `GROUPS_FILE`, and `MODELS_DIR` if needed. Back up the production
users file, groups file, model assets, and environment file separately from
application releases.
