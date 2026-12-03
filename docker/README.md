# Container deployment

The image runs the embeddyn Lab as a web server on port 8710 (`embeddyn lab --host 0.0.0.0 --allow-remote`). It keeps
its data, your parts and its access token in `/data`, projects and firmware in `/workspace`, and optional tools in
`/toolchains` (a portable Renode in `/toolchains/renode`).

```bash
docker compose up -d --build
docker compose logs embeddyn | grep token     # open http://127.0.0.1:8710/?token=... once
```

The Compose file publishes the port on localhost only. See the [deployment guide](../docs/DEPLOYMENT_LOCAL.md#container)
for the published image (`installers/server/docker-compose.yml`) and the token.
