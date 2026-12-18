"""Used ONLY during `docker build` to run collectstatic with production static storage.

It never touches the database and must never be used to run the application.
"""

from .base import *  # noqa: F401,F403

SECRET_KEY = "build-time-only-not-a-secret"
DEBUG = False
ALLOWED_HOSTS: list[str] = []
STORAGES["staticfiles"] = {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"}  # noqa: F405
