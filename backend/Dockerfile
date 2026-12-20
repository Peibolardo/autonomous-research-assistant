FROM python:3.13-slim

COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /uvx /bin/

ENV UV_PROJECT_ENVIRONMENT=/opt/venv
ENV PYTHONUNBUFFERED=1

WORKDIR /workspace/backend

COPY pyproject.toml uv.lock ./

RUN uv sync --locked --no-install-project

EXPOSE 8000

CMD ["uv", "run", "--locked", "python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload", "--reload-dir", "app"]