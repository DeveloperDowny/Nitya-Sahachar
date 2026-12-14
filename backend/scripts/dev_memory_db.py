"""Run the server on an in-memory database (development only; data is lost when it stops).

Useful when MongoDB isn't running yet:  uv run python scripts/dev_memory_db.py
For anything real, use docker compose (local MongoDB) or set MONGODB_URI (e.g. MongoDB Atlas).
"""

import mongomock
import uvicorn

from app import db

db.use(mongomock.MongoClient()["sahachar"])

if __name__ == "__main__":
    from app.main import app

    uvicorn.run(app, host="127.0.0.1", port=3000)
