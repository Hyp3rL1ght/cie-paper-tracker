# Legacy Docker and Tailscale setup

These commands are for the existing Docker deployment. Use the [native desktop guide](../README.md) for a new preview install, or [move a Docker workspace to native](workspaces.md#move-from-docker-to-native). Keep the original production volume and private routing intact.

## Production installation with Docker Compose (port 8080)

Install Docker Engine with the Compose v2 plugin (or Docker Desktop), start Docker, then run this command from the repository root.

```sh
docker compose up --build -d
```

Open **[localhost:8080](http://localhost:8080)**. The first build downloads dependencies and base images. Subsequent starts of the built image work offline. The single service serves the API and frontend from the same origin. Compose publishes only on IPv4 loopback.

| Operation | Command |
| --- | --- |
| Inspect status | `docker compose ps` |
| Read server logs | `docker compose logs --tail=100 tracker` |
| Stop | `docker compose stop` |
| Start again | `docker compose start` |
| Restart | `docker compose restart tracker` |
| Remove the container and retain data | `docker compose down` |

SQLite, PDFs and pre-restore backups live under `/data` in the Compose-managed `tracker-data` named volume. Use the same project directory and Compose project name on subsequent starts. **Removing the volume deletes its contents.**

**Update** by downloading a full backup in Settings, putting the reviewed application update in the project directory, then running `docker compose up --build -d` again. The server applies versioned SQLite migrations during startup. The Android sync development branch protects existing laptop data by requiring migrations to run on a disposable copy outside the live data path. See [laptop journal and recovery](laptop-journal.md) and the [Phase 8 verification record](phase-8-progress.md).

For isolated exchange development and held PDF recovery, see the [Stage 8.2 runbook](phase-8-laptop-exchange.md).

## Private access with Tailscale Serve

With Tailscale Serve already proxying to `http://127.0.0.1:8080`, add these entries to a local `.env` file beside `compose.yaml`. Replace the example hostname in both entries with your own Serve hostname. Use the HTTPS origin without a trailing slash.

```dotenv
TRACKER_TAILSCALE_HOST=tracker.example-tailnet.ts.net
TRACKER_TAILSCALE_ORIGIN=https://tracker.example-tailnet.ts.net
```

From the same project directory and with the same Compose project name, apply the configuration.

```sh
docker compose up --build -d tracker
```

Open the Serve HTTPS URL on your phone while connected to the tailnet. Localhost stays available. Both addresses serve the same container, database and PDFs from the existing volume. With both settings empty, access defaults to localhost.

Docker still publishes only on `127.0.0.1`. Use private Serve and restrict access to trusted devices or users in your tailnet policy. Everyone allowed to reach the Serve endpoint can read and edit the single workspace. Keep the local `.env` file out of version control. The repository already ignores it.
