# Contributing

Atlas Search is a solo project by Alby. Issues and pull requests with clear
reproduction steps are welcome.

## Run locally

```bash
cp .env.example .env

cd backend
uv sync --group dev            # or: uv sync --all-extras --group dev (includes semantic search)

cd ../frontend
npm install                    # or: bun install
```

Start the servers in two terminals:

```bash
cd backend && uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
cd frontend && npm run dev     # or: bun run dev
```

Open <http://127.0.0.1:3000>. The local admin login is `admin` / `atlas-local-admin`.
On Windows you can also double-click `start-atlas.bat`.

## Test and check

```bash
cd backend
uv run pytest -q
uv run ruff check app tests
uv run ruff format --check app tests

cd ../frontend
npm run typecheck              # or: bun run typecheck
npm run build                  # or: bun run build
```

Please run these before you open a pull request. Keep changes small and add a
test for any change in ranking, query parsing, or crawler safety. For more
detail see [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md).
