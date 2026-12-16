"""
conftest.py — shared test setup.
Owner: Member 3

Tests use an in-memory database, so they never touch mersal.db.
This must run BEFORE `server.context` is imported anywhere.
"""
import os

os.environ["MERSAL_DB"] = ":memory:"
