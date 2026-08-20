# Marks `app/middleware/` as a Python package so the individual
# middleware classes (logging, metrics, rate_limit, request_id,
# security_headers) can be imported as `app.middleware.*` and attached
# to the FastAPI app in app/main.py. Intentionally empty - there is no
# shared middleware base class here, each middleware is independent.
