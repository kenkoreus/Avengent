CREATE TABLE IF NOT EXISTS artifact_versions (
    entry_id TEXT PRIMARY KEY, agent_id TEXT NOT NULL, task_id TEXT NOT NULL,
    artifact_id TEXT NOT NULL, run_id TEXT NOT NULL, kind TEXT NOT NULL,
    version TEXT NOT NULL, location TEXT NOT NULL, digest TEXT NOT NULL,
    size INTEGER NOT NULL, indexed_at TEXT NOT NULL, shared_at TEXT);
CREATE INDEX IF NOT EXISTS artifact_scope ON artifact_versions(agent_id, task_id, indexed_at);
CREATE TABLE IF NOT EXISTS artifact_events (
    entry_id TEXT NOT NULL, actor INTEGER NOT NULL, action TEXT NOT NULL, at TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS production_channel (
    singleton INTEGER PRIMARY KEY CHECK(singleton=1), scope TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS task_channels (
    task_id TEXT PRIMARY KEY, scope TEXT NOT NULL
);
CREATE VIEW IF NOT EXISTS scoped_artifacts AS
    SELECT a.rowid AS position,a.*,coalesce(c.scope,'legacy') AS scope FROM artifact_versions a
    LEFT JOIN task_channels c ON c.task_id=a.task_id;
CREATE TABLE IF NOT EXISTS catalog_pending (
    task_id TEXT PRIMARY KEY, generation INTEGER NOT NULL DEFAULT 1,
    due REAL NOT NULL DEFAULT 0, failures INTEGER NOT NULL DEFAULT 0
);
