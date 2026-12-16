"""
context.py — creates the ONE shared instance of each server component.
Owner: Member 1

Every other module imports from here, e.g. `from server.context import router`,
so all of them share the same database, the same list of online users, etc.
"""
from server import config
from server.core.router import MessageRouter
from server.core.sessions import SessionManager
from server.db.database import Database
from server.metrics.metrics import Metrics

db = Database(config.DB_PATH)
metrics = Metrics()
sessions = SessionManager(db, metrics)
router = MessageRouter(db, sessions, metrics)
