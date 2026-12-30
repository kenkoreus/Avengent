"""Durable production checkpoints, versioned decisions and dashboard delivery."""

import time
import uuid

from core.exceptions import InvalidAction

QUERY = """SELECT a.*,t.status,t.script_version,v.version,v.state AS voice,v.done,v.total,
 j.state AS visuals,ai.phase,ai.reason,y.video_id,y.state AS youtube
 FROM assisted_runs a JOIN tasks t USING(task_id)
 LEFT JOIN voice_jobs v ON v.task_id=t.task_id AND v.version=(
 SELECT max(version) FROM voice_jobs WHERE task_id=t.task_id)
 LEFT JOIN visual_jobs j ON j.task_id=t.task_id AND j.version=v.version
 LEFT JOIN jobs ai ON ai.task_id=t.task_id
 LEFT JOIN youtube_posts y ON y.task_id=t.task_id"""
ACTIVE = ("SELECT", "RENDER", "PACKAGE", "CHECK_HD")
STALE = "Bảng đã thay đổi. Hãy dùng nút trên bản mới nhất."


def get_run(store, key):
    with store.connection() as db:
        row = db.execute(QUERY + " WHERE a.task_id=?", (key,)).fetchone()
        return dict(row) if row else None


def change(store, row, **updates):
    if not updates.keys() <= {
        "stage",
        "due",
        "token",
        "revision",
        "paused",
        "message",
        "displayed",
        "next_edit",
        "attempts",
        "error",
        "effects",
        "highlight",
    }:
        raise ValueError("unknown production field")
    fields = ",".join(f"{k}=?" for k in updates)
    bump = int("stage" in updates or ("paused" in updates and not row["token"]))
    if bump:
        fields += ",displayed=NULL"
    with store.connection(True) as db:
        result = db.execute(
            f"""UPDATE assisted_runs SET {fields},generation=generation+?
            WHERE task_id=? AND generation=? AND token IS ?""",
            (*updates.values(), bump, row["task_id"], row["generation"], row["token"]),
        )
        if not result.rowcount:
            raise InvalidAction(STALE)


def take(store):
    with store.connection(True) as db:
        now = time.time()
        row = db.execute(
            QUERY
            + """ WHERE a.paused=0 AND a.due<=? AND t.status='SCRIPT_APPROVED'
            AND v.state='VOICE_APPROVED' AND v.script_version=t.script_version AND j.state='VISUAL_READY'
            AND a.stage IN ('WAIT','SELECT','RENDER','PACKAGE','CHECK_HD')
            ORDER BY a.due,a.rowid LIMIT 1""",
            (now,),
        ).fetchone()
        if not row:
            return
        stage = row["stage"]
        if stage == "WAIT":
            stage = "SELECT" if row["public_visuals"] else "RENDER"
        token = uuid.uuid4().hex
        db.execute(
            "UPDATE assisted_runs SET stage=?,token=?,due=? WHERE task_id=?",
            (stage, token, now + 120, row["task_id"]),
        )
        return dict(row, stage=stage, token=token)


def auto_voice(store, job):
    with store.connection(True) as db:
        row = db.execute(
            """UPDATE voice_jobs SET state='VOICE_APPROVED',lease=NULL,due=NULL
        WHERE task_id=? AND version=? AND state='WAITING_VOICE_APPROVAL' AND lease=?
        AND EXISTS(SELECT 1 FROM assisted_runs WHERE task_id=? AND stage='WAIT' AND paused=0)
        AND EXISTS(SELECT 1 FROM tasks WHERE task_id=? AND status='SCRIPT_APPROVED' AND script_version=?)
        RETURNING version""",
            (
                job["task_id"],
                job["version"],
                job["lease"],
                job["task_id"],
                job["task_id"],
                job["script_version"],
            ),
        ).fetchone()
        if not row:
            raise InvalidAction(STALE)
        store.queue_visual(db, job["task_id"], job["version"])
        store.event(db, job["task_id"], 0, "audio_qa_pass", str(job["version"]))


def redo_voice(store, row, actor, scene):
    key = row["task_id"]
    with store.connection(True) as db:
        if (
            not 1 <= scene <= row["total"]
            or not db.execute(
                """UPDATE assisted_runs SET stage='WAIT',
        generation=generation+1,revision=NULL,attempts=0,error=NULL,due=0
        WHERE task_id=? AND generation=? AND stage='REVIEW' AND token IS NULL
        AND NOT EXISTS(SELECT 1 FROM youtube_posts WHERE task_id=?)""",
                (key, row["generation"], key),
            ).rowcount
        ):
            raise InvalidAction(STALE)
        store.queue_voice(db, key, row["script_version"], row["channel"], row["version"] + 1, scene - 1)
        store.event(db, key, actor, "redo_voice_scene", str(scene))


def pending(store, restore=False):
    with store.connection() as db:
        return [
            dict(row)
            for row in db.execute(
                QUERY
                + """ WHERE a.next_edit<=?
         AND (a.displayed IS NULL OR a.stage NOT IN ('CANCELLED','FINISHED'))""",
                (float("inf") if restore else time.time(),),
            )
        ]
