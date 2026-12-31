"""Transactional voice queue, leases and versioned approval outbox."""

import time
import uuid

from core.exceptions import InvalidAction
from infrastructure.visual_queue import VisualQueue

LEASE = 90


class VoiceQueue(VisualQueue):
    def queue_voice(self, db, key, script_version, channel, version=1, redo=None):
        db.execute(
            """INSERT INTO voice_jobs(task_id,version,script_version,channel,state,redo)
            VALUES(?,?,?,?,'VOICE_QUEUED',?)""",
            (key, version, script_version, channel, redo),
        )

    def voice_status(self, key):
        with self.connection() as db:
            row = db.execute(
                "SELECT * FROM voice_jobs WHERE task_id=? ORDER BY version DESC LIMIT 1", (key,)
            ).fetchone()
            return dict(row) if row else None

    def voice_views(self):
        with self.connection() as db:
            return db.execute(
                "SELECT task_id,version FROM voice_jobs WHERE state='WAITING_VOICE_APPROVAL'"
            ).fetchall()

    def start_voice(self, key, actor, channel):
        with self.connection(True) as db:
            row = db.execute(
                """SELECT script_version FROM tasks WHERE task_id=? AND status='SCRIPT_APPROVED'""", (key,)
            ).fetchone()
            if not row:
                raise InvalidAction("Cần duyệt kịch bản trước.")
            old = db.execute(
                "SELECT * FROM voice_jobs WHERE task_id=? ORDER BY version DESC LIMIT 1", (key,)
            ).fetchone()
            if not old:
                if db.execute("SELECT 1 FROM voice_reviews WHERE task_id=?", (key,)).fetchone():
                    raise InvalidAction("Bản thu cũ đã tồn tại. Dùng /voice action:preview.")
                self.queue_voice(db, key, row[0], channel)
            elif old["state"] == "VOICE_FAILED" and old["script_version"] == row[0]:
                db.execute(
                    """UPDATE voice_jobs SET state='VOICE_QUEUED',error=NULL,due=0,attempts=0
                    WHERE task_id=? AND version=?""",
                    (key, old["version"]),
                )
            else:
                raise InvalidAction("Đã có bản audio. Kiểm tra /status.")
            self.event(db, key, actor, "voice_start", str(row[0]))

    def claim_voice(self, delivery=False, *, assisted_only=False, manual_only=False):
        with self.connection(True) as db:
            stamp = time.time()
            states = ("WAITING_VOICE_APPROVAL",) * 2 if delivery else ("VOICE_QUEUED", "VOICE_RENDERING")
            row = db.execute(
                """SELECT v.*,s.script FROM voice_jobs v JOIN tasks t USING(task_id)
                JOIN script_versions s ON s.task_id=v.task_id AND s.version=v.script_version
                JOIN workflow_threads w USING(task_id)
                WHERE v.state IN (?,?) AND v.due<=? AND v.message_id IS NULL AND w.sync_due IS NULL AND NOT EXISTS
 (SELECT 1 FROM assisted_runs a WHERE a.task_id=v.task_id AND (a.paused=1 OR a.stage='CANCELLED'))
                AND t.status='SCRIPT_APPROVED' AND t.script_version=v.script_version
                AND (?=0 OR (v.error IS NULL AND EXISTS
                  (SELECT 1 FROM assisted_runs a WHERE a.task_id=v.task_id AND a.stage='WAIT')))
                AND (?=0 OR v.error IS NOT NULL OR NOT EXISTS
                  (SELECT 1 FROM assisted_runs a WHERE a.task_id=v.task_id AND a.stage='WAIT'))
                ORDER BY v.due,v.rowid LIMIT 1""",
                (*states, stamp, assisted_only, manual_only),
            ).fetchone()
            if not row:
                return
            token = uuid.uuid4().hex
            state = row["state"] if delivery else "VOICE_RENDERING"
            db.execute(
                """UPDATE voice_jobs SET state=?,lease=?,due=? WHERE task_id=? AND version=?""",
                (state, token, stamp + LEASE, row["task_id"], row["version"]),
            )
            return dict(row, lease=token, state=state)

    def update_voice(self, job, *, release=False, **values):
        if not values.keys() <= {
            "state",
            "done",
            "total",
            "error",
            "seconds",
            "attempts",
            "message_id",
            "due",
        }:
            raise ValueError("Voice fields")
        if release:
            values["lease"] = None
        else:
            values["due"] = time.time() + LEASE
        with self.connection(True) as db:
            changes = ",".join(f"{column}=?" for column in values)
            result = db.execute(
                f"""UPDATE voice_jobs SET {changes}
                WHERE task_id=? AND version=? AND lease=? AND state=?""",
                (*values.values(), job["task_id"], job["version"], job["lease"], job["state"]),
            )
            if not result.rowcount:
                raise InvalidAction("Phiên xử lý audio đã hết hiệu lực.")

    def decide_voice(self, key, version, actor, action, redo=None):
        state = {"approve": "VOICE_APPROVED", "reject": "VOICE_REJECTED", "regenerate": "VOICE_SUPERSEDED"}[
            action
        ]
        with self.connection(True) as db:
            row = db.execute(
                """UPDATE voice_jobs SET state=?,lease=NULL,due=NULL
                WHERE task_id=? AND version=? AND state='WAITING_VOICE_APPROVAL'
                AND EXISTS (SELECT 1 FROM tasks t WHERE t.task_id=voice_jobs.task_id
                    AND t.script_version=voice_jobs.script_version AND t.status='SCRIPT_APPROVED')
                RETURNING *""",
                (state, key, version),
            ).fetchone()
            if not row:
                raise InvalidAction("Audio đã xử lý hoặc phiên bản đã cũ.")
            if action == "approve":
                self.queue_visual(db, key, version)
            if action == "regenerate":
                if redo is not None and not 0 <= redo < row["total"]:
                    raise InvalidAction("Số cảnh không hợp lệ.")
                self.queue_voice(db, key, row["script_version"], row["channel"], version + 1, redo)
                state = "VOICE_QUEUED"
            self.event(db, key, actor, "voice_" + action, f"v{version} scene={redo}")
        return state
