import time
import uuid

from core.state import WAITING


class ApprovalOutbox:
    def claim(self):
        # Lease expires after a crash. Only its owner may acknowledge delivery.
        with self.connection(True) as db:
            stamp = time.time()
            row = db.execute(
                """SELECT o.*,v.script,EXISTS(
                SELECT 1 FROM jobs j WHERE j.task_id=o.task_id) AS generated FROM approval_outbox o
                JOIN script_versions v USING(task_id,version)
                JOIN tasks t ON t.task_id=o.task_id AND t.script_version=o.version
                LEFT JOIN workflow_threads w ON w.task_id=t.task_id
                WHERE t.status=? AND o.message_id IS NULL AND o.due<=?
                AND w.sync_due IS NULL
                ORDER BY o.due,o.rowid LIMIT 1""",
                (WAITING, stamp),
            ).fetchone()
            if row:
                lease = uuid.uuid4().hex
                db.execute(
                    "UPDATE approval_outbox SET lease=?,due=?,attempts=attempts+1 WHERE task_id=? AND version=?",
                    (lease, stamp + 120, row["task_id"], row["version"]),
                )
                return dict(row, lease=lease)

    def finish(self, job, message_id):
        delay = min(300, 5 * 2 ** min(job["attempts"], 6))
        with self.connection(True) as db:
            db.execute(
                """UPDATE approval_outbox SET lease=NULL,message_id=?,due=?
                          WHERE task_id=? AND version=? AND lease=?""",
                (message_id, time.time() + delay, job["task_id"], job["version"], job["lease"]),
            )
