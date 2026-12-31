BEGIN IMMEDIATE;
CREATE TABLE IF NOT EXISTS performance (
    guild INTEGER NOT NULL, owner INTEGER NOT NULL, task_id TEXT NOT NULL,
    start TEXT NOT NULL, end TEXT NOT NULL, views INTEGER NOT NULL,
    minutes REAL NOT NULL, retention REAL NOT NULL, ctr REAL, origin TEXT NOT NULL,
    recorded TEXT NOT NULL, PRIMARY KEY(guild,owner,task_id,start,end));
CREATE TABLE IF NOT EXISTS growth_proposals (
    guild INTEGER NOT NULL, owner INTEGER NOT NULL, task_id TEXT NOT NULL,
    code TEXT NOT NULL, note TEXT NOT NULL, expires INTEGER NOT NULL,
    PRIMARY KEY(guild,owner,task_id));
CREATE TABLE IF NOT EXISTS youtube_posts (
    task_id TEXT PRIMARY KEY, revision TEXT NOT NULL, video_id TEXT UNIQUE,
    state TEXT NOT NULL, publish_at TEXT, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS voice_reviews (
    task_id TEXT NOT NULL, version INTEGER NOT NULL, revision TEXT NOT NULL,
    approved INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(task_id, version));
CREATE TABLE IF NOT EXISTS tasks (
    task_id TEXT PRIMARY KEY, creator_id INTEGER NOT NULL,
    topic TEXT NOT NULL, instructions TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL, script TEXT NOT NULL DEFAULT '',
    script_version INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT NOT NULL,
    actor_id INTEGER NOT NULL, action TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '', at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS script_versions (
    task_id TEXT NOT NULL, version INTEGER NOT NULL, script TEXT NOT NULL,
    PRIMARY KEY(task_id,version));
INSERT OR IGNORE INTO script_versions
    SELECT task_id,script_version,script FROM tasks WHERE script_version>0;
CREATE TABLE IF NOT EXISTS approval_outbox (
    task_id TEXT NOT NULL, version INTEGER NOT NULL, channel_id INTEGER NOT NULL,
    due REAL NOT NULL DEFAULT 0, attempts INTEGER NOT NULL DEFAULT 0,
    lease TEXT, message_id INTEGER, PRIMARY KEY(task_id,version));
CREATE TABLE IF NOT EXISTS jobs (
    task_id TEXT PRIMARY KEY, channel INTEGER NOT NULL, options TEXT NOT NULL,
    phase TEXT NOT NULL DEFAULT 'RESEARCHING', due REAL DEFAULT 0, lease TEXT,
    attempts INTEGER DEFAULT 0, feedback TEXT, reason TEXT, search TEXT);
CREATE TABLE IF NOT EXISTS sources (
    task_id TEXT, url TEXT, title TEXT, fetched TEXT, excerpt TEXT, status TEXT,
    PRIMARY KEY(task_id,url));
CREATE TABLE IF NOT EXISTS source_details (
    task_id TEXT, url TEXT, published TEXT, author TEXT, publisher_name TEXT,
    PRIMARY KEY(task_id,url),
    FOREIGN KEY(task_id,url) REFERENCES sources(task_id,url) ON DELETE CASCADE);
CREATE TABLE IF NOT EXISTS calls (
    id INTEGER PRIMARY KEY, task_id TEXT, day TEXT, model TEXT, status TEXT,
    latency_ms INTEGER, input_tokens INTEGER, output_tokens INTEGER);
CREATE INDEX IF NOT EXISTS calls_day ON calls(day);
CREATE TABLE IF NOT EXISTS pause_notices (
    id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT UNIQUE, due REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS draft_candidates (
    task_id TEXT NOT NULL, round INTEGER NOT NULL, score INTEGER NOT NULL,
    body TEXT NOT NULL, PRIMARY KEY(task_id,round));
CREATE TABLE IF NOT EXISTS workflow_threads (
    task_id TEXT PRIMARY KEY, engine TEXT NOT NULL CHECK(engine IN ('legacy','langgraph')),
    version INTEGER DEFAULT 0, action TEXT, sync_due REAL,
    sync_token TEXT, busy_until REAL DEFAULT 0);
INSERT OR IGNORE INTO workflow_threads(task_id,engine) SELECT task_id,'legacy' FROM tasks;
CREATE INDEX IF NOT EXISTS workflow_pending ON workflow_threads(sync_due)
    WHERE sync_due IS NOT NULL;
CREATE INDEX IF NOT EXISTS pending_due ON approval_outbox(due)
    WHERE message_id IS NULL;
CREATE TABLE IF NOT EXISTS channel_memory (
    guild INTEGER NOT NULL, owner INTEGER NOT NULL, key TEXT NOT NULL,
    topic TEXT NOT NULL, version INTEGER NOT NULL, note TEXT NOT NULL,
    expires INTEGER NOT NULL, PRIMARY KEY(guild,owner,key)
);
CREATE TABLE IF NOT EXISTS growth_lessons (
    guild INTEGER NOT NULL, owner INTEGER NOT NULL, task_id TEXT NOT NULL,
    code TEXT NOT NULL, rule TEXT NOT NULL, approved INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(guild,owner,task_id,approved));
CREATE TRIGGER IF NOT EXISTS drop_pending_lesson AFTER DELETE ON growth_proposals
BEGIN
    DELETE FROM growth_lessons WHERE guild=OLD.guild AND owner=OLD.owner
        AND task_id=OLD.task_id AND approved=0;
END;
CREATE TRIGGER IF NOT EXISTS drop_approved_lesson AFTER DELETE ON channel_memory
BEGIN
    DELETE FROM growth_lessons WHERE guild=OLD.guild AND owner=OLD.owner
        AND task_id=OLD.key AND approved=1;
END;
CREATE INDEX IF NOT EXISTS memory_expiry ON channel_memory(expires);
CREATE TABLE IF NOT EXISTS quota_windows (
    call_id INTEGER PRIMARY KEY REFERENCES calls(id) ON DELETE CASCADE,
    started INTEGER NOT NULL, tokens INTEGER NOT NULL CHECK(tokens>=0)
);
CREATE INDEX IF NOT EXISTS quota_started ON quota_windows(started);
CREATE TABLE IF NOT EXISTS voice_jobs (
 task_id TEXT NOT NULL, version INTEGER NOT NULL, script_version INTEGER NOT NULL,
 channel INTEGER NOT NULL, state TEXT NOT NULL, redo INTEGER, done INTEGER DEFAULT 0,
 total INTEGER DEFAULT 0, due REAL DEFAULT 0, lease TEXT, attempts INTEGER DEFAULT 0,
 message_id INTEGER, error TEXT, seconds REAL,
 PRIMARY KEY(task_id, version),
 FOREIGN KEY(task_id, script_version) REFERENCES script_versions(task_id, version)
);
CREATE INDEX IF NOT EXISTS voice_due ON voice_jobs(state,due);
CREATE TABLE IF NOT EXISTS visual_jobs (
 task_id TEXT PRIMARY KEY,version INTEGER NOT NULL,state TEXT NOT NULL,
 due REAL,lease TEXT,revision TEXT,attempts INTEGER DEFAULT 0,error TEXT,message_id INTEGER
);

CREATE TABLE IF NOT EXISTS assisted_runs (
 task_id TEXT PRIMARY KEY REFERENCES tasks(task_id), channel INTEGER NOT NULL,
 message INTEGER, public_visuals INTEGER NOT NULL DEFAULT 0,
 stage TEXT NOT NULL DEFAULT 'WAIT', revision TEXT, error TEXT, attempts INTEGER DEFAULT 0,
 paused INTEGER DEFAULT 0, token TEXT, due REAL DEFAULT 0, generation INTEGER DEFAULT 0,
 displayed TEXT, next_edit REAL DEFAULT 0, effects INTEGER DEFAULT 1, highlight INTEGER DEFAULT 1
);

CREATE TRIGGER IF NOT EXISTS catalog_script AFTER INSERT ON script_versions

BEGIN
    INSERT INTO catalog_pending(task_id) VALUES(NEW.task_id)
    ON CONFLICT(task_id) DO UPDATE SET generation=generation+1,due=0,failures=0;
END;

CREATE TRIGGER IF NOT EXISTS catalog_voice AFTER UPDATE OF state ON voice_jobs
WHEN NEW.state='WAITING_VOICE_APPROVAL' AND OLD.state!=NEW.state
BEGIN
    INSERT INTO catalog_pending(task_id) VALUES(NEW.task_id)
    ON CONFLICT(task_id) DO UPDATE SET generation=generation+1,due=0,failures=0;
END;

CREATE TRIGGER IF NOT EXISTS catalog_visual AFTER UPDATE OF state ON visual_jobs
WHEN NEW.state='VISUAL_READY' AND OLD.state!=NEW.state
BEGIN
    INSERT INTO catalog_pending(task_id) VALUES(NEW.task_id)
    ON CONFLICT(task_id) DO UPDATE SET generation=generation+1,due=0,failures=0;
END;

CREATE TRIGGER IF NOT EXISTS catalog_render AFTER UPDATE OF stage ON assisted_runs
WHEN NEW.stage IN ('PACKAGE','REVIEW') AND OLD.stage!=NEW.stage
BEGIN
    INSERT INTO catalog_pending(task_id) VALUES(NEW.task_id)
    ON CONFLICT(task_id) DO UPDATE SET generation=generation+1,due=0,failures=0;
END;
