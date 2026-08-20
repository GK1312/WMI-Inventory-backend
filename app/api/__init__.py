# Marks `app/api/` as a Python package so its route modules
# (e.g. `app.api.health`) can be imported. Intentionally empty - route
# modules are wired into the app individually in app/main.py, there is
# no aggregating router here yet.
