"""Synchronous business transactions. Call from asyncio.to_thread."""

import json
import time
import uuid
from datetime import datetime

from agents.content.refiner import MAX_ROUNDS, PHASE, TARGET
from agents.content.story import draft_summary
from core.exceptions import InvalidAction
from core.state import DECISIONS, WAITING, now
from infrastructure.database import Database
from infrastructure.outbox import ApprovalOutbox
from infrastructure.quota import daily_used, minute_used, window
from infrastructure.voice_queue import VoiceQueue


class Store(VoiceQueue, ApprovalOutbox, Database):
    def has_graph_tasks(self):
        with self.connection() as db:
            return (
                db.execute("SELECT 1 FROM workflow_threads WHERE engine='langgraph' LIMIT 1").fetchone()
                is not None
            )

    def get(self, task_id):
        with self.connection() as db:
            return db.execute("SELECT * FROM tasks WHERE task_id=?", (task_id.upper(),)).fetchone()

    def queue_catalog(self, key):
        with self.connection(True) as db:
            db.execute(
                """INSERT INTO catalog_pending(task_id) VALUES(?)
                ON CONFLICT(task_id) DO UPDATE SET generation=generation+1,due=0,failures=0""",
                (key.upper(),),
            )

    def in_scope(self, key):
        with self.connection() as db:
            return (
                db.execute(
                    """SELECT 1 FROM tasks t LEFT JOIN task_channels c USING(task_id)
              WHERE t.task_id=? AND coalesce(c.scope,'legacy')=?""",
                    (key, self.scope),
                ).fetchone()
                is not None
            )

    def scoped_recent(self):
        with self.connection() as db:
            return db.execute(
                """SELECT t.task_id,t.status,t.topic FROM tasks t
              LEFT JOIN task_channels c USING(task_id) WHERE coalesce(c.scope,'legacy')=?
              ORDER BY t.created_at DESC,t.rowid DESC LIMIT 10""",
                (self.scope,),
            ).fetchall()

    def recent(self):
        with self.connection() as db:
            return db.execute(
                "SELECT task_id,status,topic FROM tasks ORDER BY created_at DESC,rowid DESC LIMIT 10"
            ).fetchall()

    @staticmethod
    def event(db, task_id, actor, action, detail=""):
        db.execute(
            "INSERT INTO events(task_id,actor_id,action,detail,at) VALUES(?,?,?,?,?)",
            (task_id, actor, action, detail, now()),
        )

    def create(
        self, actor, topic, instructions, options=None, channel=None, *, assisted=False, public_visuals=False
    ):
        task_id = "AVG-" + uuid.uuid4().hex[:8].upper()
        with self.connection(True) as db:
            db.execute(
                """INSERT INTO tasks(task_id,creator_id,topic,instructions,status,created_at,updated_at)
                          VALUES(?,?,?,?,'NEW',?,?)""",
                (task_id, actor, topic, instructions, now(), now()),
            )
            if assisted:
                db.execute(
                    "INSERT INTO assisted_runs(task_id,channel,public_visuals,next_edit) VALUES(?,?,?,?)",
                    (task_id, channel, public_visuals, time.time() + 60),
                )
            if db.execute("SELECT 1 FROM production_channel WHERE scope<>?", (self.scope,)).fetchone():
                raise ValueError("AVENGENT_CHANNEL")
            db.execute("INSERT INTO task_channels VALUES(?,?)", (task_id, self.scope))
            self.event(db, task_id, actor, "create", topic)
            db.execute(
                "INSERT INTO workflow_threads(task_id,engine) VALUES(?,?)",
                (task_id, self.engine if options is not None else "legacy"),
            )
            if options is not None:
                db.execute(
                    "INSERT INTO jobs(task_id,channel,options) VALUES(?,?,?)",
                    (task_id, channel, json.dumps(options)),
                )
        return task_id

    def submit(self, task_id, actor, script, channel):
        if not script.strip() or len(script) > 1800:
            raise InvalidAction("Kịch bản cần từ 1 đến 1800 ký tự.")
        with self.connection(True) as db:
            row = db.execute(
                """UPDATE tasks SET script=?,script_version=script_version+1,status=?,updated_at=?
                                WHERE task_id=? AND status IN ('NEW','REVISION_REQUESTED')
                                RETURNING script_version""",
                (script, WAITING, now(), task_id),
            ).fetchone()
            if not row:
                raise InvalidAction("Không thấy task hoặc trạng thái không cho phép gửi script.")
            version = row[0]
            db.execute("DELETE FROM jobs WHERE task_id=?", (task_id,))
            self.publish(db, task_id, actor, version, script, channel)
        return version

    def publish(self, db, task_id, actor, version, script, channel):
        db.execute("INSERT INTO script_versions VALUES(?,?,?)", (task_id, version, script))
        db.execute(
            "INSERT INTO approval_outbox(task_id,version,channel_id) VALUES(?,?,?)",
            (task_id, version, channel),
        )
        self.event(db, task_id, actor, "submit_script", str(version))
        self.signal(db, task_id, version, "wait")

    @staticmethod
    def signal(db, task_id, version, action):
        # Persist the interrupt or decision in the same transaction as its business effect.
        db.execute(
            """UPDATE workflow_threads SET version=?,action=?,sync_due=0
                      WHERE task_id=? AND engine='langgraph'""",
            (version, action, task_id),
        )

    def claim_signal(self):
        with self.connection(True) as db:
            stamp = time.time()
            token = uuid.uuid4().hex
            row = db.execute(
                """UPDATE workflow_threads SET sync_token=?,busy_until=?
                WHERE task_id=(SELECT task_id FROM workflow_threads WHERE engine='langgraph'
                AND sync_due<=? AND busy_until<=? ORDER BY sync_due,rowid LIMIT 1)
                RETURNING task_id,version,action,sync_token""",
                (token, stamp + 60, stamp, stamp),
            ).fetchone()
            return dict(row) if row else None

    def finish_signal(self, signal, success):
        with self.connection(True) as db:
            # A click may have superseded a pending "wait" during checkpoint I/O.
            db.execute(
                """UPDATE workflow_threads SET busy_until=0,sync_token=NULL,
                sync_due=CASE WHEN version=? AND action=? THEN ? ELSE sync_due END
                WHERE task_id=? AND sync_token=?""",
                (
                    signal["version"],
                    signal["action"],
                    None if success else time.time() + 15,
                    signal["task_id"],
                    signal["sync_token"],
                ),
            )

    def decide(self, task_id, version, actor, action, feedback=None, limits=None, *, voice=False):
        target = DECISIONS[action]
        with self.connection(True) as db:
            changed = db.execute(
                """UPDATE tasks SET status=?,updated_at=?
                                    WHERE task_id=? AND status=? AND script_version=?""",
                (target, now(), task_id, WAITING, version),
            )
            if not changed.rowcount:
                raise InvalidAction("Phiên bản đã cũ hoặc đã được xử lý.")
            if action == "revise" and feedback and limits:
                maximum, daily = limits
                if (
                    db.execute("SELECT count(*) FROM calls WHERE task_id=?", (task_id,)).fetchone()[0]
                    >= maximum
                ):
                    raise InvalidAction("Đã hết lượt AI của task. Bản hiện tại vẫn chờ duyệt.")
                if daily_used(db, now()) >= daily:
                    raise InvalidAction("Đã hết lượt AI hôm nay. Bản hiện tại vẫn chờ duyệt.")
            if action == "approve" and voice:
                channel = db.execute(
                    "SELECT channel_id FROM approval_outbox WHERE task_id=? AND version=?", (task_id, version)
                ).fetchone()
                if not channel:
                    raise InvalidAction("Không tìm thấy kênh duyệt.")
                self.queue_voice(db, task_id, version, channel[0])
            db.execute("DELETE FROM approval_outbox WHERE task_id=? AND version=?", (task_id, version))
            if action == "revise" and feedback:
                db.execute(
                    """UPDATE jobs SET feedback=?,phase='SCRIPT_DRAFTING',due=0,
                              attempts=0,reason=NULL WHERE task_id=?""",
                    (json.dumps(feedback), task_id),
                )
            self.event(db, task_id, actor, action, str(version))
            self.signal(db, task_id, version, action)
        return target

    def retry(self, task_id, actor, channel):
        with self.connection(True) as db:
            row = db.execute(
                "SELECT script_version FROM tasks WHERE task_id=? AND status=?", (task_id, WAITING)
            ).fetchone()
            if not row:
                raise InvalidAction("Task không chờ duyệt.")
            result = db.execute(
                """INSERT INTO approval_outbox(task_id,version,channel_id) VALUES(?,?,?)
                ON CONFLICT(task_id,version) DO UPDATE SET channel_id=excluded.channel_id,
                due=0,attempts=0,lease=NULL,message_id=NULL WHERE lease IS NULL OR due<=?""",
                (task_id, row[0], channel, time.time()),
            )
            if not result.rowcount:
                raise InvalidAction("Đang gửi, vui lòng thử lại sau.")
            self.event(db, task_id, actor, "retry_approval", str(row[0]))

    def state(self, db, key, status, reason=""):
        row = db.execute(
            "UPDATE tasks SET status=?,updated_at=? WHERE task_id=? RETURNING creator_id",
            (status, now(), key),
        ).fetchone()
        self.event(db, key, row[0], status, reason)

    def quota(self, settings, key=None):
        with self.connection() as db:
            db.execute("BEGIN")
            stamp = now()
            _, reset = window(stamp)
            used = daily_used(db, stamp)
            rpm, tpm = minute_used(db, stamp)
            task = None
            if key:
                if not db.execute("SELECT 1 FROM jobs WHERE task_id=?", (key,)).fetchone():
                    raise InvalidAction("Không tìm thấy task AI.")
                task = db.execute("SELECT count(*) FROM calls WHERE task_id=?", (key,)).fetchone()[0]
            return dict(
                used=used,
                rpm=rpm,
                tpm=tpm,
                internal_remaining=max(0, int(settings.daily * (0.8 if settings.use_buffer else 1.0)) - used),
                google_remaining=max(0, settings.daily - used),
                task=task,
                reset=int(reset.timestamp()),
            )

    def wake_daily(self, db, settings):
        # Same BEGIN IMMEDIATE transaction as claiming work. Never replay ambiguous calls.
        today = window(now())[0].isoformat(timespec="seconds")
        row = db.execute(
            """SELECT j.task_id FROM jobs j JOIN tasks t USING(task_id)
            JOIN workflow_threads w USING(task_id)
            WHERE j.reason='DAILY_LIMIT' AND t.status='PAUSED' AND j.due IS NULL
            AND j.lease IS NULL AND w.sync_due IS NULL AND t.updated_at<?
            AND NOT EXISTS(SELECT 1 FROM calls c WHERE c.task_id=j.task_id AND c.status='STARTED')
            ORDER BY t.updated_at,j.rowid LIMIT 1""",
            (today,),
        ).fetchone()
        if not row:
            return
        key = row[0]
        factor = 0.8 if settings.use_buffer else 1.0
        limit = Store.budget(db, key, int(settings.daily * factor), settings.maximum)
        if limit == "DAILY_LIMIT":
            return
        if limit == "TASK_LIMIT":
            db.execute("UPDATE jobs SET reason=? WHERE task_id=?", (limit, key))
            self.state(db, key, "PAUSED", limit)
            return
        db.execute("UPDATE jobs SET due=0,reason=NULL,attempts=0 WHERE task_id=?", (key,))
        self.state(db, key, "RETRY_PENDING", "daily_reset")

    def take(self, engine="legacy", *, settings=None):
        with self.connection(True) as db:
            if settings is not None and engine is None:
                self.wake_daily(db, settings)
            stamp = time.time()
            row = db.execute(
                """SELECT j.*,t.topic,t.instructions,t.script,t.script_version,t.creator_id,t.status,
                w.engine FROM jobs j JOIN tasks t USING(task_id) JOIN workflow_threads w USING(task_id)
                WHERE j.due<=? AND w.sync_due IS NULL AND (? IS NULL OR w.engine=?)
                ORDER BY j.due,j.rowid LIMIT 1""",
                (stamp, engine, engine),
            ).fetchone()
            if not row:
                return
            key = row["task_id"]
            if db.execute(
                "UPDATE calls SET status='UNKNOWN' WHERE task_id=? AND status='STARTED'", (key,)
            ).rowcount:
                # Never replay a request with unknown provider outcome automatically.
                if row["phase"] == PHASE:
                    self.release_best(db, row, "UNKNOWN")
                    return
                self.state(db, key, "PAUSED", "UNKNOWN")
                db.execute("UPDATE jobs SET due=NULL,lease=NULL,reason='UNKNOWN' WHERE task_id=?", (key,))
                return
            lease = uuid.uuid4().hex
            db.execute("UPDATE jobs SET due=?,lease=? WHERE task_id=?", (stamp + 180, lease, key))
            if row["status"] != row["phase"]:
                self.state(db, key, row["phase"])
            sources = [
                {
                    k: v
                    for k, v in dict(r).items()
                    if v is not None or k not in ("author", "published", "publisher_name")
                }
                for r in db.execute(
                    """SELECT s.*,d.author,d.published,d.publisher_name FROM sources s
                LEFT JOIN source_details d USING(task_id,url) WHERE s.task_id=? ORDER BY s.rowid""",
                    (key,),
                )
            ]
            job = dict(
                row,
                lease=lease,
                options=json.loads(row["options"]),
                sources=sources,
                feedback=json.loads(row["feedback"] or "null"),
            )
            if row["phase"] == PHASE:
                best, scores = self.candidates(db, key)
                job.update(script=best["body"], round=len(scores))
            return job

    def owned(self, db, job):
        if not db.execute(
            "SELECT 1 FROM jobs WHERE task_id=? AND lease=? AND due>?",
            (job["task_id"], job["lease"], time.time()),
        ).fetchone():
            raise InvalidAction("Lease expired")

    @staticmethod
    def save_sources(db, key, rows, refresh=False):
        sql = "INSERT OR IGNORE INTO sources VALUES(?,?,?,?,?,?)"
        if refresh:
            sql = """INSERT INTO sources VALUES(?,?,?,?,?,?)
                ON CONFLICT(task_id,url) DO UPDATE SET title=excluded.title,fetched=excluded.fetched,
                excerpt=excluded.excerpt,status=excluded.status WHERE sources.status!='OK'"""
        for row in rows:
            url = row["url"]
            if db.execute(
                sql, (key, url, row["title"], row["fetched"], row["excerpt"], row["status"])
            ).rowcount:
                db.execute(
                    "INSERT OR REPLACE INTO source_details VALUES(?,?,?,?,?)",
                    (key, url, row.get("published"), row.get("author"), row.get("publisher_name")),
                )

    def researched(self, job, sources, search):
        with self.connection(True) as db:
            self.owned(db, job)
            key = job["task_id"]
            self.save_sources(db, key, sources, refresh=True)
            if not any(s["status"] == "OK" for s in sources):
                db.execute("UPDATE jobs SET search=? WHERE task_id=?", (search, key))
                self.insufficient(db, key)
                return
            db.execute(
                """UPDATE jobs SET search=?,phase='SCRIPT_DRAFTING',due=0,lease=NULL,
                          attempts=0 WHERE task_id=?""",
                (search, key),
            )
            self.state(db, key, "SCRIPT_DRAFTING", search)

    def insufficient(self, db, key):
        db.execute(
            """UPDATE jobs SET phase='RESEARCHING',due=NULL,lease=NULL,
                      reason='RESEARCH_INSUFFICIENT' WHERE task_id=?""",
            (key,),
        )
        self.state(db, key, "PAUSED", "RESEARCH_INSUFFICIENT")
        db.execute("INSERT OR IGNORE INTO pause_notices(task_id) VALUES(?)", (key,))

    def add_sources(self, job, rows, status):
        with self.connection(True) as db:
            self.owned(db, job)
            self.save_sources(db, job["task_id"], rows)

            self.event(db, job["task_id"], job["creator_id"], "additional_research", status)

    def notice(self):
        with self.connection(True) as db:
            row = db.execute(
                """SELECT n.id,n.task_id,j.channel FROM pause_notices n
                JOIN jobs j USING(task_id) WHERE n.due<=? AND j.reason='RESEARCH_INSUFFICIENT'
                ORDER BY n.id LIMIT 1""",
                (time.time(),),
            ).fetchone()
            if row:
                db.execute("UPDATE pause_notices SET due=? WHERE id=?", (time.time() + 120, row["id"]))
            return row

    def notified(self, notice_id):
        with self.connection(True) as db:
            db.execute("DELETE FROM pause_notices WHERE id=?", (notice_id,))

    @staticmethod
    def budget(db, key, daily, maximum, stamp=None):
        if daily_used(db, stamp or now()) >= daily:
            return "DAILY_LIMIT"
        if db.execute("SELECT count(*) FROM calls WHERE task_id=?", (key,)).fetchone()[0] >= maximum:
            return "TASK_LIMIT"

    def reserve(self, job, model, daily, maximum, *, rpm=12, tpm=200000, tokens=0, settings=None):
        with self.connection(True) as db:
            self.owned(db, job)
            stamp = now()
            day = stamp[:10]
            key = job["task_id"]
            factor = 0.8 if (settings and settings.use_buffer) else 1.0
            limit = Store.budget(db, key, int(daily * factor), maximum, stamp)
            if limit:
                return limit
            requests, used = minute_used(db, stamp)
            if tokens > int(tpm * factor):
                return "INPUT_LIMIT"
            if requests >= int(rpm * factor):
                return "RPM_LIMIT"
            if used + tokens > int(tpm * factor):
                return "TPM_LIMIT"
            call_id = db.execute(
                "INSERT INTO calls(task_id,day,model,status) VALUES(?,?,?,'STARTED')", (key, day, model)
            ).lastrowid
            db.execute(
                "INSERT INTO quota_windows(call_id,started,tokens) VALUES(?,?,?)",
                (call_id, int(datetime.fromisoformat(stamp).timestamp()), tokens),
            )
            return call_id

    @staticmethod
    def candidates(db, key, *, comparison=None):
        rows = db.execute("SELECT * FROM draft_candidates WHERE task_id=? ORDER BY round", (key,)).fetchall()
        if comparison is not None and len(rows) > 1:
            comparison.extend(
                draft_summary(json.loads(row["body"]), row["round"], row["score"]) for row in rows
            )
        return max(rows, key=lambda r: r["score"]), [row["score"] for row in rows]

    def release_best(self, db, job, reason):
        key = job["task_id"]
        comparison = []
        best, scores = self.candidates(db, key, comparison=comparison)
        brief = json.loads(best["body"])
        brief["improvement"] = dict(scores=scores, selected_round=best["round"], reason=reason)
        if comparison:
            brief["improvement"]["comparison"] = comparison
        script = json.dumps(brief, ensure_ascii=False, indent=2)
        if not db.execute(
            """UPDATE tasks SET script=?,script_version=1,status=?,updated_at=?
                              WHERE task_id=? AND script_version=0""",
            (script, WAITING, now(), key),
        ).rowcount:
            raise InvalidAction("Draft already published")
        self.publish(db, key, job["creator_id"], 1, script, job["channel"])
        self.event(db, key, job["creator_id"], "improvement_finished", reason)
        db.execute(
            """UPDATE jobs SET phase='SCRIPT_DRAFTING',due=NULL,reason=NULL,
                      lease=NULL,attempts=0 WHERE task_id=?""",
            (key,),
        )

    def checkpoint(self, db, job, result, settings):
        key = job["task_id"]
        current = job.get("round", 0)
        score = result["quality"]["score"]
        db.execute(
            "INSERT INTO draft_candidates VALUES(?,?,?,?)",
            (key, current, score, json.dumps(result, ensure_ascii=False)),
        )
        self.event(db, key, job["creator_id"], "draft_scored", f"{current}:{score}")
        maximum = min(job["options"]["improvement_rounds"], settings.improvement_rounds, MAX_ROUNDS)
        factor = 0.8 if settings.use_buffer else 1.0
        reason = Store.budget(db, key, int(settings.daily * factor), settings.maximum)
        if score >= TARGET:
            reason = "TARGET_MET"
        elif current >= maximum:
            reason = "ROUND_LIMIT"
        elif current and score <= json.loads(job["script"])["quality"]["score"]:
            reason = "NO_GAIN"
        if reason:
            self.release_best(db, job, reason)
        else:
            self.state(db, key, PHASE, str(current + 1))
            db.execute(
                """UPDATE jobs SET phase=?,due=0,lease=NULL,attempts=0,reason=NULL
                          WHERE task_id=?""",
                (PHASE, key),
            )

    def complete(
        self, job, result=None, error=None, retry=False, call=None, metrics=(0, 0, 0), settings=None
    ):
        with self.connection(True) as db:
            self.owned(db, job)
            key = job["task_id"]
            if call:
                db.execute(
                    "UPDATE calls SET status=?,latency_ms=?,input_tokens=?,output_tokens=? WHERE id=?",
                    (error or "OK", *metrics, call),
                )
            due = None
            if not call and error in ("RPM_LIMIT", "TPM_LIMIT"):
                db.execute(
                    "UPDATE jobs SET lease=NULL,due=?,reason=? WHERE task_id=?",
                    (time.time() + 61, error, key),
                )
                self.state(db, key, "RETRY_PENDING", error)
                return
            if error and job["phase"] == PHASE and not retry:
                self.release_best(db, job, error)
                return
            if (
                not error
                and settings
                and not job["script_version"]
                and job["options"].get("improvement_rounds", 0) > 0
            ):
                self.checkpoint(db, job, result, settings)
                return
            if error == "RESEARCH_INSUFFICIENT":
                self.insufficient(db, key)
                return
            if error:
                if retry:
                    due = time.time() + 10 * 2 ** min(job["attempts"], 5)
                self.state(db, key, "RETRY_PENDING" if retry else "PAUSED", error)
            else:
                version = job["script_version"] + 1
                script = json.dumps(result, ensure_ascii=False, indent=2)
                db.execute(
                    "UPDATE tasks SET script=?,script_version=?,status=?,updated_at=? WHERE task_id=?",
                    (script, version, WAITING, now(), key),
                )
                self.publish(db, key, job["creator_id"], version, script, job["channel"])
            db.execute(
                "UPDATE jobs SET due=?,reason=?,lease=NULL,attempts=attempts+1 WHERE task_id=?",
                (due, error, key),
            )

    def resume(self, key, urls=None):
        with self.connection(True) as db:
            row = db.execute(
                """SELECT j.* FROM jobs j JOIN tasks t USING(task_id)
                WHERE task_id=? AND t.status='PAUSED' AND due IS NULL AND reason IS NOT NULL
                AND lease IS NULL""",
                (key,),
            ).fetchone()
            if not row:
                raise InvalidAction("Task chưa tạm dừng.")
            options = json.loads(row["options"])
            phase = row["phase"]
            if urls:
                options["urls"] = urls
            if (
                urls
                or not db.execute("SELECT 1 FROM sources WHERE task_id=? AND status='OK'", (key,)).fetchone()
            ):
                phase = "RESEARCHING"
            db.execute(
                """UPDATE jobs SET due=0,reason=NULL,attempts=0,phase=?,options=?
                          WHERE task_id=?""",
                (phase, json.dumps(options), key),
            )
            db.execute("DELETE FROM pause_notices WHERE task_id=?", (key,))
            self.state(db, key, "RETRY_PENDING", "manual")

    def status_snapshot(self, key):
        with self.connection(True) as db:
            return db.execute(
                """SELECT t.task_id,t.topic,t.status,t.script_version,j.phase,j.search,j.reason,
                                 w.engine,w.sync_due FROM tasks t LEFT JOIN jobs j USING(task_id)
                                 LEFT JOIN workflow_threads w USING(task_id)
                                 WHERE t.task_id=?""",
                (key.upper(),),
            ).fetchone()

    def review_copy(self, key, version=None):
        with self.connection(True) as db:
            row = db.execute(
                """SELECT v.task_id,v.version,v.script FROM script_versions v
                JOIN tasks t USING(task_id) WHERE v.task_id=? AND v.version=COALESCE(?,t.script_version)""",
                (key.upper(), version),
            ).fetchone()
            if not row:
                raise InvalidAction("Không tìm thấy phiên bản kịch bản.")
            return row

    def job_info(self, key):
        with self.connection(True) as db:
            return db.execute("SELECT reason,search FROM jobs WHERE task_id=?", (key,)).fetchone()
