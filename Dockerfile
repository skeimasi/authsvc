# syntax=docker/dockerfile:1

# ---- builder: resolve and install dependencies into a virtualenv -----------------
FROM python:3.12-slim AS builder
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
ARG REQUIREMENTS_FILE=requirements/base.txt
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
WORKDIR /build
COPY requirements/ requirements/
RUN pip install -r ${REQUIREMENTS_FILE}

# ---- runtime: small image, non-root user, no build tooling ------------------------
FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    DJANGO_SETTINGS_MODULE=config.settings.production
RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid app --home-dir /app --shell /usr/sbin/nologin app
COPY --from=builder /opt/venv /opt/venv
WORKDIR /app
COPY --chown=app:app . .
# Static files are collected at build time with a dedicated settings module that
# needs no secrets and never touches the database.
RUN DJANGO_SETTINGS_MODULE=config.settings.build DATABASE_URL=postgres://build:build@localhost:5432/build \
    DJANGO_IGNORE_DOTENV=1 python manage.py collectstatic --noinput \
 && chown -R app:app /app/staticfiles
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health/live/', timeout=3).status == 200 else 1)"
CMD ["gunicorn", "config.wsgi:application", "-c", "gunicorn.conf.py"]
