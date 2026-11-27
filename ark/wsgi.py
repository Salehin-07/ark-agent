"""WSGI entry point: ``gunicorn -c python:ark.gunicorn_conf ark.wsgi:app``."""
from .app import create_app, startup

app = create_app()
startup()
