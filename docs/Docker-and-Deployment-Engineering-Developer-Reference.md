# Docker & Deployment Engineering — Developer Reference

**For Pablo · Autonomous Research Assistant (ARA)**

A living reference for infrastructure concepts learned while productizing ARA. Written for a Java/Spring Boot developer moving into Python, AI engineering and cloud deployment. The objective is to understand why the containers, network, startup order and filesystem work—not merely memorize Docker commands.

Examples use the ARA `productization` branch at commit `4b81fad158ea39cc7fb0e7765a5e163142980c4c`. Configuration excerpts reproduce the reviewed repository files. Commands and troubleshooting examples are for learning and local verification; they were not independently executed when writing this reference. The companion [Productization milestone](productization.md) explains the application-level changes.

## Quick index

| If you are wondering… | Go to |
| --- | --- |
| What actually is a container? | [1. Docker fundamentals](#1-docker-fundamentals) |
| What does each backend Dockerfile instruction do? | [2. Dockerfile instructions](#2-dockerfile-instructions) |
| Why does a non-root container fail to write a file? | [3. Linux users and permissions](#3-linux-users-and-permissions) |
| Why build Vue in Node but run it in Nginx? | [4. Multi-stage builds](#4-multi-stage-builds) |
| Why doesn't localhost refer to another container? | [5. Docker networking](#5-docker-networking) |
| How does Nginx forward /api and deliver SSE? | [6. Nginx and reverse proxying](#6-nginx-and-reverse-proxying) |
| How do I read a Compose file? | [7. Docker Compose](#7-docker-compose) |
| Why does the migration container exit? | [8. Health checks and migrations](#8-health-checks-and-migrations) |
| Where do the database and reports live? | [9. Persistent storage](#9-persistent-storage) |
| Why are .env variables sometimes missing? | [10. Environment configuration and secrets](#10-environment-configuration-and-secrets) |
| Which command should I use? | [11. Docker command reference](#11-docker-command-reference) |
| How do I diagnose common ARA deployment failures? | [12. Real troubleshooting examples](#12-real-troubleshooting-examples) |
| How do these ideas transfer to AWS? | [13. Future infrastructure evolution](#13-future-infrastructure-evolution) |

## 1. Docker fundamentals

### Dockerfile, image and container

These are three different stages of software delivery:

```mermaid
flowchart LR
    S[Source code + dependency locks] --> D[Dockerfile + build context]
    D -->|docker build| I[Image: packaged filesystem and config]
    I -->|docker run| C1[Container instance 1]
    I -->|docker run| C2[Container instance 2]
    C1 --> W1[Writable container layer]
    C2 --> W2[Separate writable layer]
```

| Concept | Meaning |
| --- | --- |
| Dockerfile | Recipe for producing an image |
| Image | Content-addressed layers and configuration used to create containers |
| Container | An instance of an image with its own execution context, configuration and writable layer |
| Registry | Service that stores image repositories and distributes images, such as Docker Hub, GHCR or ECR |

Think of a built image as a more complete deliverable than a Spring Boot JAR. A JAR contains the application and packaged dependencies; an image can also specify the OS userland, runtime, filesystem layout and startup command. Neither an image nor a Dockerfile is a running application. `docker build` packages; `docker run` creates and starts a container.

Containers generally share the host kernel, with Linux namespaces isolating views of processes, networking and mounts, and cgroups controlling resources. Virtual machines virtualize hardware and run separate guest kernels. On Windows with Linux containers, Docker Desktop typically uses a Linux VM or WSL2-backed Linux environment; the containers inside that environment share its Linux kernel. Containers are not magically secure simply because they are isolated.

### Base images, layers and cache

ARA's backend begins from `python:3.13-slim`. This is a prebuilt Linux userland and Python runtime, not a separate VM. Docker builds filesystem layers on top. Instructions that change the filesystem (e.g. RUN, COPY) contribute to layers; configuration instructions also affect image metadata and caching.

Docker attempts to reuse layers when the instruction and relevant inputs have not changed. For a common application build:

```text
Base image
  -> install package manager / copy its executable
  -> copy dependency declarations
  -> install dependencies
  -> copy source
  -> runtime configuration
```

Changing only a Python file should normally invalidate the source-copy portion and later operations, not reinstall every dependency. Changing `uv.lock` is expected to invalidate dependency installation. Cache is an optimization, not a substitute for dependency locks or reproducibility.

The **build context** is the set of files available to the build. With `docker build -f backend/Dockerfile.prod backend`, the final `backend` argument is the context; COPY paths are relative to that context, not the shell directory or the Dockerfile's parent by assumption. Docker cannot normally COPY files outside that context. `.dockerignore` filters it.

### Tags, digest and local image IDs

`ara-backend:0.1.0` is a human-readable image reference; `0.1.0` is a tag, not a guarantee of immutable contents. Rebuilding with the same tag can move it to a new image. A local image ID identifies the image configuration by digest; a registry reference pinned as `repository@sha256:...` references content-addressed published manifest/index data. Do not equate an image config ID, registry manifest digest and a running container ID.

For ARA, Compose labels images with version tags. In a release pipeline, immutable commit tags and/or digest pinning help identify exactly what was deployed. Base-image tags such as `python:3.13-slim`, `postgres:17` and `nginx:alpine` can also change over time.

When a container writes an ordinary file, the change belongs to its writable layer, not the original image. Other instances of that image do not see the change. Removing the container removes that layer; restarting the same container does not necessarily remove it. Persistent data must use a separate mount (section 9).

## 2. Dockerfile instructions

### Actual ARA backend Dockerfile

Source: `backend/Dockerfile.prod`.

```dockerfile
# Use a minimal Linux image with Python 3.13.
FROM python:3.13-slim

# Copy the uv and uvx executables from an existing image.
COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /uvx /bin/

# Create a working directory for the application.
WORKDIR /workspace/backend

# Configure the virtual environment location.
ENV UV_PROJECT_ENVIRONMENT=/opt/venv

# Prioritize executables from the virtual environment.
ENV PATH="/opt/venv/bin:$PATH"

# Output Python logs without buffering.
ENV PYTHONUNBUFFERED=1

# Copy dependency files first to benefit from Docker build caching.
COPY pyproject.toml uv.lock ./

# Install locked production dependencies.
RUN uv sync --locked --no-install-project --no-dev

# Package the application source code.
COPY app ./app

# Include database migrations and Alembic configuration.
COPY alembic ./alembic
COPY alembic.ini ./

# Create a non-root system user to run the application.
RUN groupadd --system ara \
    && useradd --system --gid ara ara

# Grant write permissions to the artifact storage directory.
RUN mkdir -p app/storage \
    && chown ara:ara app/storage

# Run the application with limited privileges.
USER ara

# Document the application's listening port.
EXPOSE 8000

# Start the FastAPI application without hot reload.
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

### Reading the instructions

| Instruction | What it does here |
| --- | --- |
| FROM | Selects the base image |
| COPY --from | Copies the uv/uvx executables from the published uv image; avoids installing the package manager through a shell script |
| WORKDIR | Sets (and if necessary creates) working directory for subsequent relative instructions and default process |
| ENV | Persists default environment variables into the image and resulting containers; also affects subsequent build instructions |
| COPY | Copies files from the build context into the image |
| RUN | Executes a command during the **build** |
| USER | Selects the user for subsequent RUN instructions and the default runtime process |
| EXPOSE | Documents the intended internal listening port; does not publish it |
| CMD | Supplies the default startup command when a container is run |

**RUN versus CMD** is essential. `RUN uv sync ...` installs the environment during image creation; it does not happen at each startup. `CMD ["python", ...]` starts a long-running process for each container; it is not executed during build. The JSON array form is an exec-form command, avoiding a surrounding shell and allowing signals to reach the invoked process directly.

`CMD` is a default, not an immutable requirement. Compose overrides it for the migration service, using the same installed Alembic executable and database migration files.

```text
Build time:   RUN uv sync  --> /opt/venv/bin/python + installed dependencies
Runtime:      CMD python -m uvicorn ...  --> starts FastAPI
Other role:   command: ["alembic", "upgrade", "head"]  --> applies schema
```

### Python environments and dependencies

- `UV_PROJECT_ENVIRONMENT=/opt/venv` tells uv where to build its virtual environment instead of the default project-local .venv.
- `PATH="/opt/venv/bin:$PATH"` makes shell/process executable resolution look in that environment first. Merely specifying UV_PROJECT_ENVIRONMENT does not accomplish the same thing. Both Python and Alembic should resolve from /opt/venv/bin.
- `PYTHONUNBUFFERED=1` avoids delayed stdout/stderr output from Python, useful for Docker logs/SSE diagnostics.
- `--locked` requires the existing lockfile to remain valid rather than silently updating resolution.
- `--no-install-project` installs dependencies without attempting to package the project's own source at this point. Source is copied later and imported from WORKDIR.
- `--no-dev` excludes the dev dependency group (pytest, Ruff, mypy). Alembic belongs in runtime dependencies because deployment uses it.

Direct dependencies are declared in pyproject.toml, e.g. FastAPI, SQLAlchemy, asyncpg, OpenAI and Alembic. Transitive dependencies are required by those packages, e.g. pieces of their HTTP, parsing or validation stacks. `uv.lock` describes resolved packages, versions and dependency relationships. A declared lower-bound version is not the same as the precise installed version.

Production starts Python directly because the build already installed the locked dependencies. There is no need to run uv's runtime synchronization before every startup; doing so could introduce unexpected filesystem writes, startup time or network access. The production image retains uv executables as packaged, but they are not required to launch Uvicorn.

### Why source is copied into production

A development container can mount the working tree and reload as source changes. The existing `docker-compose.yml` mounts the repository at /workspace, which is convenient during development but depends on host source. Production has no source mount: the image contains the exact application being deployed.

| Concern | Development | Production |
| --- | --- | --- |
| Source | Host bind mount | COPY app into image |
| Dependencies | Includes dev tools | Locked runtime dependencies |
| Startup | uv run with reload | Python directly, no reload |
| Host access | Backend and DB ports published locally | Only frontend port published locally |
| Environment | backend/.env | root .env |

The backend `.dockerignore` excludes .venv*, .env, Python caches, pytest/mypy/Ruff caches and app/storage. This prevents accidentally packaging local virtual environments (possibly Windows binaries), secrets and user reports. The frontend one excludes node_modules, dist, build, .env, other .env.* files except the example, and logs. A narrowly named ignore file does not prevent every possible secret filename; audit the context too.

Deleting a secret in a later RUN layer is not reliable removal from the image history. Do not COPY secrets initially.

## 3. Linux users and permissions

The user running Docker on Windows and the user inside a Linux container are different identities. Root (UID 0) has powerful privileges within the container; non-root processes can do less damage if compromised. Non-root does not remove all risks—mounts, capabilities, namespaces and host security settings still matter.

ARA creates a dedicated user and assigns ownership only where expected writable data lives.

```bash
groupadd --system ara
useradd --system --gid ara ara
mkdir -p app/storage
chown ara:ara app/storage
```

| Command | Meaning |
| --- | --- |
| groupadd --system | Create a system group |
| useradd --system --gid ara | Create a system user assigned to that group |
| mkdir -p | Create path and any missing parents; do not fail if directory already exists |
| chown ara:ara | Set owning user and group |
| chmod | Change mode bits; does not change owner |
| USER ara | Run later build commands and the default container process as ara |

Linux mode bits have three sets: owner, group, others. In `drwxr-xr-x`, d means directory; rwx/r-x/r-x means owner has read, write, execute and other classes have read and execute. Numeric modes use read=4, write=2, execute=1. `755` = rwxr-xr-x, `644` = rw-r--r--, `700` = rwx------.

For a regular file, execute means permission to execute it. For a directory, execute means traverse/look up entries, read means list names, and write plus traverse generally allows creating/deleting entries. Deleting a file is therefore largely governed by its parent directory's permissions, not just the file's own write bit.

The backend should read source, configuration and dependencies but only intentionally write reports under app/storage. The build prepares that directory; it does not recursively make the code writable by the runtime user. Python may attempt bytecode cache writes, which need not succeed for import in ordinary execution. The image is not explicitly read-only.

### Practical verification

The following are reproducible diagnostic exercises reflecting the non-root permission work from the milestone, not transcripts of executed checks. After starting the application, use the actual backend service:

```bash
docker compose -f docker-compose.prod.yml exec backend id
docker compose -f docker-compose.prod.yml exec backend whoami
docker compose -f docker-compose.prod.yml exec backend ls -ld /workspace/backend/app /workspace/backend/app/storage
docker compose -f docker-compose.prod.yml exec backend sh -c 'test -w /workspace/backend/app/storage && echo writable'
docker compose -f docker-compose.prod.yml exec backend sh -c 'test ! -w /workspace/backend/app && echo source-not-writable'
```

An explicit write test creates and removes a disposable file, not a report:

```bash
docker compose -f docker-compose.prod.yml exec backend sh -c 'set -e; f=$(mktemp /workspace/backend/app/storage/.permission-check.XXXXXX); rm "$f"'
```

On Git Bash/MSYS, path conversion may affect arguments beginning with /; use PowerShell or the MSYS correction described in section 12. Check the directory inside the **running** container, because mounting a pre-existing volume can overlay the image's ownership. Do not use blanket `chmod 777` or switch the entire backend to root merely to fix storage permissions. Determine expected UID/GID and correct the intended mount.

## 4. Multi-stage builds

The frontend is different from the backend. Vue source must be compiled/bundled, whereas the deployed website consists of static HTML, JavaScript and CSS assets. Node.js is necessary during build but the browser, not Node or Nginx, runs the resulting client-side JavaScript.

Actual `frontend/Dockerfile.prod`:

```dockerfile
# Stage 1: use Node.js to build the frontend.
FROM node:24.21-slim AS builder

# Create the frontend working directory.
WORKDIR /workspace/frontend

# Install the required pnpm version.
RUN npm install -g pnpm@12.15.0

# Copy dependency configuration and lockfile.
COPY package.json pnpm-lock.yaml ./

# Install locked dependencies, including build tools.
RUN pnpm install --frozen-lockfile

# Copy the frontend source code.
COPY . .

# Generate the production frontend files.
RUN pnpm build

# Stage 2: serve the compiled application using Nginx.
FROM nginx:alpine

# Copy only the compiled frontend from the builder stage.
COPY --from=builder /workspace/frontend/dist /usr/share/nginx/html

COPY nginx.conf /etc/nginx/conf.d/default.conf

EXPOSE 80

# Use the default Nginx startup command.
```

```mermaid
flowchart LR
    A[Vue source, TS, package.json, pnpm-lock] --> B[Node builder]
    B --> C[pnpm install and pnpm build]
    C --> D[dist HTML CSS JS]
    D -->|COPY --from=builder| E[Nginx runtime image]
    E -->|HTTP static assets| F[Browser executes JS]
```

| Component | Role |
| --- | --- |
| Node.js | JavaScript runtime used to invoke build tools |
| pnpm | JS package manager and script runner; resolves/install locked dependencies |
| TypeScript and vue-tsc | Compile-time type checking |
| Vite | Bundles frontend assets for production; development server during development |
| Nginx | Serves compiled files and forwards HTTP API calls |
| Browser | Executes Vue/Pinia/JS, renders UI, reads SSE and invokes API |

In the actual package.json, `pnpm build` runs `pnpm type-check && vite build`. Therefore the builder must include devDependencies (Vite, TypeScript, vue-tsc, plugin). Installing only production dependencies in this builder would lose required compilation tools. The runtime stage does not need node_modules, pnpm or TypeScript; it contains the Nginx image, dist output and proxy configuration. `COPY --from=builder` selects files from the named build stage, not the host filesystem.

This differs from a monolithic Spring Boot app serving its own static assets, but the principle is similar to using Maven in a build stage and copying the JAR into a smaller JRE runtime stage.

A container stays running while its primary process runs. Uvicorn remains in the foreground. The official Nginx base supplies its default foreground startup (no custom CMD here). A daemon that backgrounds and exits the primary process would not keep the container alive. The migrations container intentionally exits after its finite command.

## 5. Docker networking

### Each container has its own localhost

A network namespace gives a container its own interfaces, routing and port space. `127.0.0.1` refers to the current network namespace. The backend's localhost is the backend; the frontend's localhost is Nginx; the host browser's localhost is the host. Distinguish all three.

```text
Inside frontend:  localhost:80       -> frontend Nginx
Inside backend:   localhost:8000     -> backend Uvicorn
Inside postgres:  localhost:5432     -> PostgreSQL
On host:          localhost:8080     -> published frontend port
```

Docker networks connect containers. On the Compose-created default bridge network, service names resolve through Docker's internal DNS to the appropriate container endpoints. The containers communicate using their service names and internal ports. Container IP addresses are implementation details and may change at recreation; do not hardcode them.

### Host port versus container port

A published port maps host address/port to the container port.

```yaml
ports:
  - "127.0.0.1:8080:80"
```

127.0.0.1 is the host bind address, 8080 the host port, 80 the frontend's listening port. The mapping is for host access. Inside Compose, use `frontend:80`, not 8080. Different containers can listen on the same internal port because their network namespaces are distinct. Two distinct containers generally cannot publish the same host address and port simultaneously.

`EXPOSE 8000` in a Dockerfile is documentation/metadata, not a firewall or an automatic publication rule. A service can be reached over a shared network without EXPOSE or ports if it listens on an accessible interface and network policy allows it. Uvicorn binds to 0.0.0.0 inside its container so other containers can reach it. Binding to 127.0.0.1 inside the backend would restrict it to that container.

### Current ARA deployment

```mermaid
flowchart LR
    H[Host / browser] -->|localhost:8080| N
    subgraph D[ara-prod default network]
      N[frontend:80] -->|backend:8000| B[backend:8000]
      B -->|postgres:5432| P[(postgres:5432)]
      M[migrations] -->|postgres:5432| P
    end
    B --> O[External APIs and MCP]
```

| Connection | Address | Why |
| --- | --- | --- |
| Host → Nginx | http://localhost:8080 | Only host-published service in prod |
| Nginx → FastAPI | http://backend:8000 | Compose service DNS |
| FastAPI → PostgreSQL | postgres:5432 | Internal database service |
| Migration → PostgreSQL | postgres:5432 | Same network and runtime DB URL |
| Backend → its own MCP server | http://127.0.0.1:8000/mcp/ | Intentionally same process/container |
| Host → dev PostgreSQL | localhost:5434 | Different development Compose mapping |

The database does not need its port published in production. Nginx does not need the database directly. In the actual default Compose network, services share network reachability; separate network segmentation is a possible future improvement, not implemented isolation per service.

### Hypothetical ARA + PKB portfolio deployment

This is a conceptual future topology, not a feature of the current repo.

```mermaid
flowchart TD
    U[Portfolio visitor] --> G[HTTPS ingress / reverse proxy]
    G --> A[ARA frontend]
    G --> P[PKB frontend]
    A --> AB[ARA FastAPI]
    P --> PB[PKB Spring Boot]
    PB --> AI[PKB Python AI service]
    AB --> AD[(ARA database)]
    PB --> PD[(PKB PostgreSQL)]
    AB --> OS[(Shared or separate object storage by policy)]
    PB --> OS
```

Both Python services may listen internally on port 8000, and both databases may use 5432, provided their network identities and externally published addresses do not conflict. DNS/service names resolve within their respective networks. Different Compose projects normally have separate default networks; cross-project communication would need explicit networking or a suitable gateway/API. Separate data ownership and authorization must be designed, not inferred from port numbers.

On EC2 the same container network model can run locally on the instance; the EC2 private/public IP and AWS security groups introduce additional boundaries. Managed RDS lives outside the Compose bridge and is accessed through its database endpoint and allowed network path. An ECS or load-balanced design uses service discovery or load balancer targets, not Docker Compose service DNS across hosts.

## 6. Nginx and reverse proxying

Nginx has two responsibilities in ARA: serve the built Vue application (static HTTP server) and forward API requests (reverse proxy). A reverse proxy sits in front of upstream servers on their behalf. The browser need not know backend container names and does not have to call a separate public backend origin.

Actual `frontend/nginx.conf`:

```nginx
server {
    listen 80;

    root /usr/share/nginx/html;
    index index.html;

    # Serve the Vue single-page application.
    location / {
        try_files $uri $uri/ /index.html;
    }

    # Forward API requests to the FastAPI backend.
    location /api/ {

        # Check if we have the backend running
        proxy_pass http://backend:8000/;

        proxy_http_version 1.1;

        # Preserve real-time SSE event delivery.
        proxy_buffering off;

        # Allow long-running research operations.
        proxy_read_timeout 300s;

        # Forward original request information.
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

| Directive | Role |
| --- | --- |
| listen 80 | Listen on container port 80 |
| root | Filesystem root for static assets |
| index | Default file for directory requests |
| location / | Default static path prefix |
| try_files | Try requested file/directory, then fall back to index.html for SPA client-side routing |
| location /api/ | More specific path prefix for backend requests |
| proxy_pass | Forward matching requests to the specified upstream |
| proxy_http_version 1.1 | Use HTTP/1.1 for upstream requests |
| proxy_buffering off | Pass upstream response as it arrives instead of collecting it into proxy buffers |
| proxy_read_timeout 300s | Limit silence between successive upstream reads, not the total response lifetime |

The upstream comment is not an implemented health check. `proxy_pass` forwards; Compose's backend health condition coordinates startup.

**Trailing slash:** for this simple prefix location, `proxy_pass http://backend:8000/;` specifies a URI of /, replacing the matching /api/ prefix in the normalized request path. Without the URI slash (`proxy_pass http://backend:8000;`) the original request URI is generally passed through instead. This is important because FastAPI routes do not include the /api prefix.

| Browser request | Forwarded URI with current config |
| --- | --- |
| / | Served by Nginx from dist |
| /assets/app.js | Served as static file if present |
| /api/health | http://backend:8000/health |
| /api/sessions | http://backend:8000/sessions |
| /api/agent/run | http://backend:8000/agent/run |

The same origin (/api path) reduces cross-origin complexity. It is not authentication.

### SSE and forwarding

```mermaid
sequenceDiagram
    participant U as Browser / Vue
    participant N as Nginx
    participant A as FastAPI
    participant L as Model and tools
    U->>N: GET /
    N-->>U: index.html + JS/CSS
    U->>N: POST /api/agent/run
    N->>A: POST /agent/run
    A->>L: Run model/tool loop
    A-->>N: SSE metadata
    N-->>U: SSE metadata
    L-->>A: Tool result
    A-->>N: SSE progress events
    N-->>U: SSE progress events
    A-->>N: SSE terminal event
    N-->>U: Done/error + stream close
```

SSE is a long-lived HTTP response carrying incremental event frames. If the proxy buffers the response, progress events could arrive late or in large chunks, defeating observability. Disabling proxy response buffering allows the chunks to pass through as received; it does not guarantee exact packet timing. HTTP/1.1 is suitable for the upstream stream; the client-facing HTTP protocol is separate. The 300s read timeout must be considered alongside agent deadlines and any other proxy, SDK or cloud timeouts. Heartbeats may help long inactive streams in future.

The headers preserve request information: Host comes from the original host value as interpreted by Nginx; X-Real-IP records peer address; X-Forwarded-For appends peer to the incoming chain; X-Forwarded-Proto gives incoming scheme. Upstream applications must only trust forwarded information from trusted proxies. These are not identity credentials.

### DNS resolution versus an unavailable upstream

With a literal upstream hostname in this configuration, Nginx typically resolves it at configuration startup. If `backend` cannot be resolved, config/load may fail with "host not found in upstream". If the hostname is resolved but the backend is not listening, Nginx may start and later return 502 or another gateway error on requests. These are different problems: first DNS/network membership/start timing, then service readiness or connectivity. The Compose dependency condition helps ensure the backend is present and healthy first; it does not guarantee recovery after backend replacement or IP changes for every Nginx configuration.

## 7. Docker Compose

Compose describes **services** and the relationships between their containers, images, networks, volumes and configuration. It does not merely execute Dockerfiles in sequence. It builds/pulls the required images, creates project-scoped resources and orchestrates containers.

Actual `docker-compose.prod.yml`:

```yaml
name: ara-prod

x-backend-image: &backend-image
  image: ara-backend:0.1.0

  build:
    context: ./backend
    dockerfile: Dockerfile.prod

services:

  postgres:
    image: postgres:17

    environment:
      POSTGRES_DB: ${POSTGRES_DB}
      POSTGRES_USER: ${POSTGRES_USER}
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD}

    volumes:
      - postgres_data:/var/lib/postgresql/data

    restart: unless-stopped

    healthcheck:
      test: ["CMD-SHELL", "pg_isready -h 127.0.0.1 -U $${POSTGRES_USER} -d $${POSTGRES_DB}"]
      interval: 5s
      timeout: 5s
      retries: 5
      start_period: 10s


  backend:
    <<: *backend-image

    env_file:
      - ./.env

    volumes:
      - artifact_data:/workspace/backend/app/storage

    depends_on:
      postgres:
        condition: service_healthy
      migrations:
        condition: service_completed_successfully

    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)"]
      interval: 5s
      timeout: 5s
      retries: 5
      start_period: 10s

  frontend:
    image: ara-frontend:0.1.0

    build:
      context: ./frontend
      dockerfile: Dockerfile.prod

    ports:
      - "127.0.0.1:8080:80"

    depends_on:
      backend:
        condition: service_healthy
    
  migrations:
    <<: *backend-image

    environment:
      DATABASE_URL: ${DATABASE_URL}

    command: ["alembic", "upgrade", "head"]

    depends_on:
      postgres:
        condition: service_healthy

volumes:
  postgres_data:
  artifact_data:
```

| Compose element | Meaning |
| --- | --- |
| name | Project name used for resource grouping/prefixing |
| services | Desired service definitions |
| image | Image reference: pull/use/build result tag |
| build | Context and Dockerfile instructions for generating the image |
| command | Override the image's default CMD for this service |
| env_file | Inject environment variables from a file into this service |
| environment | Explicit environment entries; can override env_file entries |
| depends_on | Startup dependency ordering and optional conditions |
| ports | Publish host port to the container |
| volumes | Mount persistence or host files |
| restart | Container restart policy; only postgres uses unless-stopped here |

The postgres service uses a published image without a local build. Backend and frontend have both build and image fields: Compose builds from source when requested and tags the result as specified. The same image may create many containers. `container_name` is a name for a container, not the image tag; fixed names may conflict across projects and inhibit scaling. The production file does not set container_name. Compose-generated names typically resemble ara-prod-backend-1, while the development file explicitly names ara-backend and ara-postgres. Use service commands rather than depend on generated names.

### YAML reuse and migration service

`x-backend-image` is an extension field. `&backend-image` defines an anchor; `*backend-image` references the anchored mapping; `<<:` merges that mapping into backend and migrations. This avoids repeating the build configuration. It does **not** make the services the same running container. The migrations service uses the same built image with a different default command, environment and lifetime. It does not mount artifact storage or receive provider credentials because it only needs the DB URL.

```mermaid
flowchart TD
    D[backend/Dockerfile.prod] --> I[ara-backend:0.1.0]
    I --> B[Backend container: Uvicorn]
    I --> M[Migration container: Alembic upgrade head]
    B --> DB[(PostgreSQL)]
    M --> DB
```

The project default network normally takes the name ara-prod_default. Named volumes are project-scoped unless configured otherwise. The Compose project separates production resources from dev resources (unless someone deliberately overrides names with conflicting values). The `-p` flag can override project name; the final initializer relies on the top-level name.

## 8. Health checks and migrations

### Started does not mean ready

A process may exist while the database is recovering or the application is still loading settings. Starting Nginx as soon as the backend container is created can race with DNS and readiness; starting FastAPI before the database schema exists can fail during initialization.

| Condition | Meaning |
| --- | --- |
| service_started | Dependency has started (not necessarily healthy) |
| service_healthy | Dependency's health check reports healthy |
| service_completed_successfully | Finite dependency process exited successfully |

The actual postgres healthcheck:

```yaml
test: ["CMD-SHELL", "pg_isready -h 127.0.0.1 -U $${POSTGRES_USER} -d $${POSTGRES_DB}"]
interval: 5s
timeout: 5s
retries: 5
start_period: 10s
```

pg_isready asks whether a PostgreSQL server is accepting connections. It is not a schema existence test or full verification of credentials. Its host is localhost **inside postgres**, where the server runs.

```yaml
test: ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)"]
```

The backend health check uses Python's standard-library HTTP client inside the running container rather than depending on curl being installed. A failed HTTP request exits nonzero. The endpoint is a basic service health probe, not proof that OpenAI, Tavily or external MCP are all operational.

`CMD` runs the listed program directly. `CMD-SHELL` invokes a shell, enabling variable expansion and shell syntax. Compose expands `${VAR}` when reading its YAML. A double dollar (`$$`) escapes Compose interpolation so the shell in the postgres container expands `${POSTGRES_USER}` at check time.

| Timing field | Interpretation |
| --- | --- |
| interval 5s | Frequency between recurring health checks |
| timeout 5s | Maximum time allowed for a check |
| retries 5 | Consecutive failures needed to mark unhealthy |
| start_period 10s | Startup grace period during which failures do not normally count; a success can make it healthy earlier |

Health checks determine a health status. They do not automatically restart an unhealthy process by themselves. In this deployment, conditional dependencies gate initial startup; restarting failed services or maintaining readiness throughout runtime is a separate concern.

### Why use a one-shot migration container?

Alembic versioned migrations define schema changes. The project already uses SQLAlchemy entities and Alembic migration files. SQLAlchemy model classes describe a desired structure but do not by themselves create the required tables simply because the application imports them.

In Spring, `hibernate.hbm2ddl.auto=update` or `spring.jpa.hibernate.ddl-auto=update` may mutate schema during startup. This is convenient in an experiment but less transparent for managed deployments. Alembic is closer to Flyway/Liquibase: named versions are applied in a controlled order, reviewed and tracked. Production should not have every app replica attempting a migration concurrently.

```mermaid
sequenceDiagram
    participant P as PostgreSQL
    participant C as Compose
    participant M as migrations
    participant B as backend
    participant N as frontend
    C->>P: Start
    P-->>C: Healthy
    C->>M: Run alembic upgrade head
    M->>P: Read revision table and apply changes
    M-->>C: Exit 0
    C->>B: Start FastAPI
    B->>P: Verify connection, seed MCP settings
    B-->>C: /health succeeds
    C->>N: Start Nginx
```

If migration exits nonzero, the backend dependency condition is not satisfied. This is desirable: correct the database/schema problem rather than start an app whose assumptions are invalid. An exited (0) migration container is a successful completed job, not a crashed service.

This approach uses the same backend image for schema and runtime code, keeping their packaged versions aligned. It is not a zero-downtime migration strategy; those need compatibility planning, controlled migration runners, backup/rollback procedures and coordination between old/new app versions.

## 9. Persistent storage

The writable container layer is disposable. Docker offers two common mechanisms to persist or share data outside it.

| Storage | Example | Ownership/lifecycle |
| --- | --- | --- |
| Bind mount | `.:/workspace` | Host path visible inside container; source edits immediately visible |
| Named volume | `postgres_data:/var/lib/postgresql/data` | Docker-managed storage independent of ordinary container replacement |
| Container writable layer | File with no mount | Removed when container removed |
| Object storage | S3 bucket and object key | Separate API-based storage system; not a Docker mount by default |

In production ARA:

```mermaid
flowchart LR
    P[PostgreSQL container] --> D[(postgres_data)]
    B[Backend container] --> A[(artifact_data)]
    D --> M[Session, run, step, artifact metadata]
    A --> F[Markdown files]
    M -. file reference .-> F
```

The DB volume is mounted at /var/lib/postgresql/data for the actual postgres:17 image. The artifact volume is mounted at /workspace/backend/app/storage. Artifact metadata and file content are different persistence systems. Both must be preserved during backup/restore if old reports should remain downloadable. Credential decryption additionally depends on preserving the separate encryption key.

When a new volume is mounted over a populated image directory, Docker normally initializes it from that directory's existing content unless copy is disabled. A pre-existing volume overlays the directory with its own permissions and content. Changing chown in a new image does not automatically repair an old volume. Verify the running mount and use a deliberate ownership migration if necessary.

```bash
docker compose -f docker-compose.prod.yml down
```

Stops/removes service containers and networks; ordinary named volumes remain. The next up mounts them again.

```bash
# DESTRUCTIVE: explicit reset of the project's named volumes.
docker compose -f docker-compose.prod.yml down -v
```

This removes the declared named volumes (and attached anonymous volumes) unless external; for ARA it destroys persisted PostgreSQL and report files. Do not run it as a generic troubleshooting step. A DB password change in .env alone may not reinitialize a pre-existing database either; preserve data and update credentials deliberately.

### Local file storage, MinIO and S3

Local storage is simple: open a path, write, read and delete. The cost is coupling to the machine or volume. MinIO implements an S3-compatible object API, which can run locally and help learn object storage. Amazon S3 is managed object storage addressed by bucket/key, not a shared POSIX filesystem. Application code typically uses an SDK/API (put/get/delete, presigned access); it must handle authorization, retries and different consistency/transaction boundaries. PKB uses S3-compatible concepts, but ARA productization still uses local files. A future adapter can change artifact storage without relocating agent logic. It would also require a replacement for local path validation and cleanup behavior.

## 10. Environment configuration and secrets

### Build-time vs runtime

| Mechanism | When used | Example |
| --- | --- | --- |
| Dockerfile ENV | Default for build and runtime environment, stored in image metadata | PATH, PYTHONUNBUFFERED |
| Compose interpolation | Host-side Compose reads YAML and substitutes values before creating containers | `${DATABASE_URL}` |
| Compose env_file | Inject listed variables into service environment at runtime | root .env for backend |
| Compose environment | Explicitly inject or override runtime variables | Migration DATABASE_URL |
| Application settings | Runtime process reads supplied variables | Pydantic Settings |
| Vite build variables | During frontend compilation, embedded in public bundle when used | VITE_BACKEND_URL |

The .env used to interpolate Compose is not necessarily the same file as a service's env_file. The root .env serves both roles for production because Compose uses it for interpolation and backend explicitly references it for injection. In development the Compose file references backend/.env for service injection, but root Compose still needs its interpolation variables supplied (e.g. --env-file backend/.env). Passing --env-file supplies Compose interpolation values; it does not automatically inject every variable into every service. The service configuration decides what it receives.

For portability, run the final production commands from repository root with root .env. The environment of the invoking shell can take precedence over values loaded for interpolation. Explicit environment entries override service env_file entries when both set the same variable.

### Actual safe environment template

Source: root `.env.example`. These are placeholders, not actual credentials.

```dotenv
# PostgreSQL configuration
POSTGRES_DB=ara
POSTGRES_USER=ara
POSTGRES_PASSWORD=your_database_password

# Database connection within the Docker network
DATABASE_URL=postgresql+asyncpg://ara:your_database_password@postgres:5432/ara

# External provider credentials
OPENAI_API_KEY=your_openai_api_key
TAVILY_API_KEY=your_tavily_api_key

# Encryption key for persisted MCP credentials
MCP_ENCRYPTION_KEY=your_generated_fernet_key
```

Inside Docker the hostname is postgres and port 5432. For host development, backend/.env.example contains a DATABASE_URL with localhost:5434 and a separate DATABASE_URL_DOCKER with postgres:5432. The development Compose backend explicitly overrides DATABASE_URL with the Docker variant. The connection string begins `postgresql+asyncpg://`: SQLAlchemy's PostgreSQL dialect with asyncpg driver. URL-encode special characters in passwords where needed, and keep the DB password and connection URL aligned.

The example file is documentation; copy it to a local untracked .env and substitute credentials privately. Application settings use environment variables and validate the Fernet key at startup. Keep that key stable to decrypt stored MCP credentials. A production backend .env is not intended to be baked into the image. Also note that ordinary container environment variables may be visible to users who control Docker or inspect the host; they are not an encrypted vault.

Frontend config is public. Vite compiles referenced VITE_* variables into browser assets. The deployed default browser base /api is intentionally a relative public path; Nginx resolves the backend privately. Backend secrets must never be named as frontend build variables, injected into client code, or exposed by API. Setting a VITE variable on the final Nginx container does not rerun the already completed Vite build.

Future AWS options include Systems Manager Parameter Store (including SecureString) and Secrets Manager for protected secret retrieval, with IAM permissions controlling which workload can read each secret. Neither is currently implemented. A later deployment would need a secure injection approach, secret rotation design and key restoration policy.

## 11. Docker command reference

Run project-level commands from the repository root. Replace the sample container or image identifiers with actual ones from your host. Avoid outputting full inspect/config data where secrets may appear.

| Command | Purpose and arguments |
| --- | --- |
| `docker build -t ara-backend:0.1.0 -f backend/Dockerfile.prod backend` | Build and tag image; -f selects Dockerfile, last argument sets context |
| `docker images` | List locally available images with tags and IDs |
| `docker image inspect ara-backend:0.1.0` | Inspect metadata, env defaults, CMD, user, layers; use selective --format for safer output |
| `docker history ara-backend:0.1.0` | View history/instructions and approximate layer contribution |
| `docker run --rm ara-backend:0.1.0 python --version` | Create one-shot container; override CMD; delete container on exit |
| `docker exec -it CONTAINER sh` | Start shell inside a running container; -i keeps stdin, -t allocates terminal |
| `docker ps -a` | Show running and stopped containers including exited migration jobs |
| `docker logs --tail 100 CONTAINER` | Inspect last 100 log lines; -f follows |
| `docker stats` | Live resource consumption for running containers |
| `docker volume ls` | List Docker-managed volumes |
| `docker network ls` | List networks on current Docker engine |

### Compose workflow

| Command | Purpose |
| --- | --- |
| `docker compose -f docker-compose.prod.yml config --quiet` | Validate/resolve Compose config without printing the resolved secret-bearing document |
| `docker compose -f docker-compose.prod.yml build` | Build service images, without starting containers |
| `docker compose -f docker-compose.prod.yml up -d --build` | Build images, create/start services in background |
| `docker compose -f docker-compose.prod.yml ps -a` | Inspect each service, including completed migration |
| `docker compose -f docker-compose.prod.yml logs -f backend` | Follow backend logs |
| `docker compose -f docker-compose.prod.yml logs migrations` | Inspect migration job output |
| `docker compose -f docker-compose.prod.yml exec backend python --version` | Run command in current backend service container |
| `docker compose -f docker-compose.prod.yml down` | Remove project containers/networks; preserve named volumes |

`-f` selects the Compose file; it is placed before the subcommand. `-d` runs in detached mode; without it up normally attaches to application output. `--build` requests building prior to starting; `--no-build` is useful when images deliberately built earlier. `--rm` for docker run removes container on exit, not the image. For inspecting an image's user or command without dumping everything:

```bash
docker image inspect --format '{{.Config.User}} {{json .Config.Cmd}}' ara-backend:0.1.0
```

To start the application normally, the final initializer has the concise three-command flow: validate, up -d --build, ps -a. To deploy latest source locally, pull the intended branch and repeat up -d --build; a professional release should identify the exact tested commit or image digest.

## 12. Real troubleshooting examples

The developer's productization brief records the following problem areas from practical implementation. The reviewed final repository confirms their corresponding configuration choices, but full historical terminal output is not available here. The exact symptom strings below are representative, not reproduced logs. Migration failure is additionally discussed as a failure-mode exercise; do not infer that every example occurred as a real outage.

### 12.1 MSYS2/Git Bash path conversion

**Reported development problem:** running a shell using /bin/sh from Git Bash/MSYS can cause it to be interpreted as a Windows host path. The path was meant for the Linux container, not Windows.

**Diagnosis:** run the command in PowerShell, inspect the actual path argument/error, or disable MSYS argument conversion for that single command.

```bash
# Git Bash alternative, scoped to this invocation:
MSYS_NO_PATHCONV=1 docker compose -f docker-compose.prod.yml exec backend /bin/sh
# Or:
docker compose -f docker-compose.prod.yml exec backend sh
```

Inside the container, commands are interpreted by Linux; /bin/sh is not a Windows program. MSYS2 can also support MSYS2_ARG_CONV_EXCL for more targeted exclusion. Do not remove validity checks from the Docker configuration to resolve a host-shell translation issue.

### 12.2 Missing PostgreSQL tables

**Reported problem:** application can reach PostgreSQL but encounters a missing relation/table, e.g. during startup seed of MCP settings. Connection readiness and schema readiness are different.

**Diagnosis:** inspect migration logs and current schema revision, rather than repeatedly restarting FastAPI.

```bash
docker compose -f docker-compose.prod.yml ps -a
docker compose -f docker-compose.prod.yml logs migrations
```

In host development from backend/ with correct DATABASE_URL: `uv run alembic current` and `uv run alembic upgrade head`. A migration should be applied deliberately to the intended database. The production one-shot service automates that sequencing. Do not delete the volume as a first response.

### 12.3 Compose cannot resolve variables from backend/.env

**Reported problem:** missing variable warning or an invalid database environment even though backend/.env exists. Compose interpolation runs before container creation. A path declared in a service's env_file does not automatically satisfy Compose's `${...}` placeholders.

**Diagnosis:** determine which Compose file is selected, its project/working directory and which environment supplies interpolation. Validate without printing credentials.

Development example from repository root:

```bash
docker compose --env-file backend/.env -f docker-compose.yml config --quiet
```

Final production correction: root .env, root .env.example, prod env_file ./.env and explicit DATABASE_URL for migration. Run `docker compose -f docker-compose.prod.yml config --quiet`. Do not re-use the host development DATABASE_URL pointing to localhost:5434 inside Docker.

### 12.4 Nginx upstream name unresolved

**Reported problem:** upstream backend hostname fails DNS resolution at Nginx startup. A standalone nginx container started via docker run outside the Compose network will not necessarily resolve backend.

**Diagnosis:**

```bash
docker compose -f docker-compose.prod.yml ps -a
docker compose -f docker-compose.prod.yml logs frontend backend
docker network ls
```

Verify both services exist on the expected network; if frontend is running, try its DNS tools if installed. Compose service names, correct shared network and dependency conditions are the appropriate fix. A resolved hostname with a closed port instead points to a different issue (backend not listening, crashed, wrong port or bind address), often visible as a 502 when proxying. Do not hardcode an ephemeral container IP.

### 12.5 Incorrect virtual environment location

**Reported problem:** dependency installation works at build but runtime uses wrong Python or cannot locate packages/executables. UV_PROJECT_ENVIRONMENT creates an environment in the designated path; PATH controls default executable resolution.

```bash
docker compose -f docker-compose.prod.yml exec backend sh -c 'command -v python; command -v alembic'
docker compose -f docker-compose.prod.yml exec backend python -c "import sys; print(sys.executable)"
```

Expected executables resolve into /opt/venv/bin. Verify Dockerfile layers and PATH order. The final image uses both ENV settings and directly invokes Python. A stale built image may need rebuilding, not modification of the running container.

### 12.6 Migration failure prevents backend startup

**Failure-mode exercise:** database is healthy but Alembic exits nonzero. Backend remains blocked by service_completed_successfully.

**Diagnosis:** inspect the migration job's status and logs to find the original DB error or migration conflict.

```bash
docker compose -f docker-compose.prod.yml ps -a
docker compose -f docker-compose.prod.yml logs migrations
```

Check DB URL, credentials, revision consistency and migration files; fix source/config and rebuild or rerun the intended deployment. Do not bypass the condition or stamp a revision without verifying schema. An exited zero job is expected; an exited nonzero job is not. Back up persistent data before corrective schema work.

### 12.7 Malformed database URL

**Reported problem:** scheme `ostgresql+asyncpg` is missing the leading p; SQLAlchemy cannot recognize the intended dialect/driver. This differs from a correct URL with a DNS or authentication error.

Correct format:

```dotenv
DATABASE_URL=postgresql+asyncpg://ara:YOUR_PASSWORD@postgres:5432/ara
```

Verify the scheme, host, port and URL encoding of credential special characters in a private settings file. Do not print the real connection string in logs or public issue reports. Use the root internal URL for deployment; host development uses its published port. Recreate/restart services with corrected runtime configuration.

### 12.8 Non-root artifact permissions

**Reported development concern:** document generation must write to the artifact directory under the non-root user. A read-only or root-owned mounted storage path can result in PermissionError even while the rest of the app runs normally.

**Diagnosis:** use section 3 commands to inspect identity, storage owner/mode and a disposable write. Compare a clean named volume with an existing volume when appropriate; do not delete data just to test.

**Correction:** the final Dockerfile creates app/storage and chowns it to ara:ara before USER ara. A previously existing volume may require a deliberate, narrowly scoped ownership adjustment. Do not switch all application operations to root. Verify an actual report is created through the document generator after fixing permissions.

### A general diagnostic order

```mermaid
flowchart TD
    A[Deployment not working] --> B{Compose config valid?}
    B -->|No| C[Inspect interpolation and file paths]
    B -->|Yes| D{Database healthy?}
    D -->|No| E[DB logs/volume/env]
    D -->|Yes| F{Migration exited 0?}
    F -->|No| G[Migration logs and DB schema]
    F -->|Yes| H{Backend healthy?}
    H -->|No| I[Backend logs, settings and venv]
    H -->|Yes| J{Browser / API works?}
    J -->|No| K[Nginx logs, DNS, paths, ports]
    J -->|Yes| L[Check SSE, tools and artifact persistence]
```

## 13. Future infrastructure evolution

Productization creates portable building blocks, not a deployed AWS system. Avoid adding every cloud service at once.

| AWS/infrastructure concept | Relates to existing ARA concept | When it matters |
| --- | --- | --- |
| EC2 | Linux host running Docker/Compose | Initial controlled remote deployment; host patches and firewall are your responsibility |
| ECR | Container registry | Push tested images and deploy by version/digest rather than building source on every host |
| ECS | Container orchestration | Multiple tasks/services, managed deployment/health/recovery needs |
| RDS | PostgreSQL server | Managed database durability, backups, networking and scaling |
| S3 | Artifact volume's future replacement | Shared durable object storage across replicas |
| IAM | Permission boundary for cloud APIs | Workload roles instead of long-lived cloud access keys |
| CI/CD | Tests, build, deployment | Reproducible validation and promotion of immutable artifacts |
| Load balancing | Proxy ingress | Route traffic to healthy instances, TLS termination and scaling |
| Distributed coordination | SessionOperationManager evolution | Concurrent replicas or workers acting on shared sessions |

A minimal future approach might start with one EC2 instance and container images, with restricted ingress, authenticated demo access and proper HTTPS/secrets. Moving the database to RDS or reports to S3 becomes useful when durability, scaling, backups or operational constraints justify it. ECS changes task networking/discovery; Compose service DNS is not a cross-host architecture. Load balancers must be configured for SSE behavior and timeout constraints.

A crucial application-level issue: ARA's asyncio locks and in-memory MCP settings are process-scoped. Adding multiple backend workers/replicas without redesigning synchronization and settings consistency would reintroduce races. Consider database coordination, distributed workflow ownership or another robust mechanism after specifying required guarantees. The current single-process assumptions are deliberate for local portfolio deployment.

Before public portfolio access, introduce authentication and authorization, ownership isolation of sessions/artifacts, integration credential isolation or controlled demo credentials, provider cost quotas/rate limits, network and TLS controls, secret rotation and observability. A loopback-bound local service is not equivalent to a hardened cloud service.

## Key takeaways for technical interviews

- An image is a package, a container is its running instance; use dependency locks and build cache.
- Runtime can be smaller and more reproducible than a development environment; compile frontend assets in a builder stage.
- A container's localhost refers to itself. Internal service names and ports differ from host-published ports.
- A reverse proxy forwards HTTP without exposing internal service addresses; SSE requires attention to buffering and inactivity limits.
- Readiness and schema migration are separate concerns. Successful one-shot exit is expected behavior for Alembic.
- Named volumes outlive containers; database metadata, artifact contents and encryption keys have distinct persistence needs.
- Build-time and runtime environment are different; Compose interpolation and container injection are also different.
- Non-root processes need deliberate writable locations, not unrestricted filesystem permissions.
- Docker local deployment is a strong foundation for cloud engineering, but scaling requires application-level guarantees as well.

## Source and further reading

Primary examples: [ARA productization snapshot](https://github.com/Peibolardo/autonomous-research-assistant/tree/4b81fad158ea39cc7fb0e7765a5e163142980c4c), specifically backend/Dockerfile.prod, frontend/Dockerfile.prod, frontend/nginx.conf, docker-compose.prod.yml, root and backend .env.example, application initializer, and the development Compose/Dockerfile.

Official documentation for ongoing study:

- [Dockerfile reference](https://docs.docker.com/reference/dockerfile/)
- [Multi-stage builds](https://docs.docker.com/build/building/multi-stage/)
- [Docker Compose networking](https://docs.docker.com/compose/how-tos/networking/)
- [Compose startup order](https://docs.docker.com/compose/how-tos/startup-order/)
- [Compose variable interpolation](https://docs.docker.com/compose/how-tos/environment-variables/variable-interpolation/)
- [Docker volumes](https://docs.docker.com/engine/storage/volumes/)
- [Nginx HTTP proxy module](https://nginx.org/en/docs/http/ngx_http_proxy_module.html)
- [uv Docker integration](https://docs.astral.sh/uv/guides/integration/docker/)
- [Alembic tutorial](https://alembic.sqlalchemy.org/en/latest/tutorial.html)
- [AWS Well-Architected Framework](https://docs.aws.amazon.com/wellarchitected/latest/framework/welcome.html)

These are learning links, not claims that the current project implements the corresponding future services. Revisit this reference as ARA evolves into a publicly demonstrable application.
