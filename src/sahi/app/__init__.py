"""Sahi Darwaza web app (FastAPI): citizen, assisted intake, desk, radar, IVR simulator, about.

Entry point: ``sahi.app.server:app``. Build with ``create_app(engine=None, store=None)``.
The app never calls a model itself; every model call goes through the Engine (``sahi.engine``),
which goes through ``sahi.embed`` (logged to data/runtime/model_calls.jsonl).
"""
