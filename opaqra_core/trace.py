
import time
import uuid
import sqlite3

from contextlib import closing


class SecurityTrace:

    def __init__(self, db_path, resource):

        self.db_path = str(db_path)
        self.resource = resource

        with closing(sqlite3.connect(self.db_path)) as conn:

            with conn:

                conn.executescript("""
                    CREATE TABLE IF NOT EXISTS security_events (
                        event_id TEXT PRIMARY KEY,
                        resource TEXT NOT NULL,
                        event_type TEXT NOT NULL,
                        endpoint TEXT NOT NULL,
                        http_status INTEGER NOT NULL,
                        latency_ms REAL NOT NULL,
                        recorded_at REAL NOT NULL
                    );

                    CREATE INDEX IF NOT EXISTS trace_timestamp
                    ON security_events(recorded_at);
                """)

    def record(
        self,
        event_type,
        endpoint,
        http_status,
        latency_ms
    ):

        with closing(sqlite3.connect(
            self.db_path,
            timeout=5
        )) as conn:

            with conn:

                conn.execute("""
                    INSERT INTO security_events
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (
                    str(uuid.uuid4()),
                    self.resource,
                    event_type,
                    endpoint,
                    int(http_status),
                    round(latency_ms, 3),
                    time.time()
                ))
