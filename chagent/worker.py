"""صف کار — یک worker، یک همزمانی، فاصلهٔ سخت بین کارها، پاکسازی فایل موقت."""
import threading, time, json, traceback
from pathlib import Path
from . import db, replays, config

def _run_download(payload):
    ch = payload["channel"]
    out, topic, sc = replays.download_replay(ch)
    size = out.stat().st_size
    return {"file": str(out), "topic": topic, "size": size,
            "speakers": len(sc.get("all_primary_speaker_user_profiles") or [])}

def worker_loop(bot_send=None):  # noqa
    while True:
        job = db.next_job()
        if not job:
            time.sleep(3); continue
        jid, kind, payload_s = job
        payload = json.loads(payload_s)
        result, status = "", "done"
        try:
            if kind == "download":
                result = json.dumps(_run_download(payload), ensure_ascii=False)
            elif kind == "speaker":
                from . import features
                spks, topic, tmp = features.per_speaker_audio(payload["channel"])
                files = [{"name": n, "file": str(f)} for n, f in spks]
                result = json.dumps({"speaker_files": files, "topic": topic, "tmp": str(tmp)}, ensure_ascii=False)
            elif kind == "clip":
                from . import features
                out, cap = features.build_clip(payload["channel"], payload.get("offset", 0), payload.get("dur", 30))
                result = json.dumps({"file": str(out), "topic": cap}, ensure_ascii=False)
            else:
                status, result = "failed", json.dumps({"error": "unknown kind"})
        except Exception as e:
            status = "failed"
            result = json.dumps({"error": str(e)}, ensure_ascii=False)
            traceback.print_exc()
        db.finish_job(jid, result, status)
        if bot_send:
            try: bot_send(jid, kind, payload, status, result)
            except Exception: pass
        # پاکسازی فایلهای موقت قدیمی (بالای ۲۴ ساعت) — قانون چکلیست
        for d in config.WORKDIR.iterdir():
            if d.is_dir() and time.time() - d.stat().st_mtime > 86400:
                import shutil; shutil.rmtree(d, ignore_errors=True)
        time.sleep(config.JOB_GAP_S)  # صف سخت: حداقل ۶۰ث بین دو کار

def start(bot_send=None):
    threading.Thread(target=worker_loop, args=(bot_send,), daemon=True).start()
