import time
import uuid

from core.exceptions import InvalidAction


class VisualQueue:
    def queue_visual(self, db, key, version):
        result = db.execute(
            """INSERT INTO visual_jobs(task_id,version,state,due) VALUES(?,?,'VISUAL_QUEUED',0)
        ON CONFLICT(task_id) DO UPDATE SET version=excluded.version,state='VISUAL_QUEUED',
        due=0,lease=NULL,revision=NULL,attempts=0,error=NULL,message_id=NULL
        WHERE visual_jobs.state IN ('VISUAL_FAILED','VISUAL_READY')""",
            (key, version),
        )
        if not result.rowcount:
            raise InvalidAction("Đang tạo hoặc gửi hình. Xem /status.")

    def start_visual(self, key):
        with self.connection(True) as db:
            row = db.execute(
                "SELECT version,state FROM voice_jobs WHERE task_id=? ORDER BY version DESC LIMIT 1", (key,)
            ).fetchone()
            if not row or row["state"] != "VOICE_APPROVED":
                raise InvalidAction("Cần duyệt audio trước.")
            self.queue_visual(db, key, row["version"])

    def visual_status(self, key):
        with self.connection() as db:
            return db.execute("SELECT * FROM visual_jobs WHERE task_id=?", (key,)).fetchone()

    def claim_visual(self, *, delivery_only=False, production_only=False):
        with self.connection(True) as db:
            stamp = time.time()
            row = db.execute(
                """SELECT j.*,v.script_version,v.channel FROM visual_jobs j
                JOIN voice_jobs v USING(task_id,version) JOIN tasks t USING(task_id)
                WHERE j.due<=? AND v.state='VOICE_APPROVED' AND NOT EXISTS
 (SELECT 1 FROM assisted_runs a WHERE a.task_id=j.task_id AND (a.paused=1 OR a.stage='CANCELLED')) AND t.status='SCRIPT_APPROVED'
                AND t.script_version=v.script_version
                AND (?=0 OR (j.revision IS NOT NULL AND NOT EXISTS
                  (SELECT 1 FROM assisted_runs a WHERE a.task_id=j.task_id)))
                AND (?=0 OR j.revision IS NULL OR EXISTS (SELECT 1 FROM assisted_runs a WHERE a.task_id=j.task_id))
                ORDER BY j.due,j.rowid LIMIT 1""",
                (stamp, delivery_only, production_only),
            ).fetchone()
            if not row:
                return
            token = uuid.uuid4().hex
            db.execute(
                "UPDATE visual_jobs SET lease=?,due=?,state=? WHERE task_id=?",
                (
                    token,
                    stamp + 600,
                    "VISUAL_SENDING" if row["revision"] else "VISUAL_RENDERING",
                    row["task_id"],
                ),
            )
            return dict(row, lease=token)

    def finish_visual(self, job, state, *, revision=None, message=None, error=None, delay=None):
        with self.connection(True) as db:
            db.execute(
                """UPDATE visual_jobs SET state=?,lease=NULL,revision=coalesce(?,revision),
                message_id=?,error=?,attempts=attempts+?,due=? WHERE task_id=? AND lease=?""",
                (
                    state,
                    revision,
                    message,
                    error,
                    int(bool(error)),
                    None if delay is None else time.time() + delay,
                    job["task_id"],
                    job["lease"],
                ),
            )
