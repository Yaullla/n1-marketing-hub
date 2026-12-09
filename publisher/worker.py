#!/usr/bin/env python3
import argparse, hashlib, hmac, json, os, re, sqlite3, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib import error, request
from uuid import uuid4

UTC = timezone.utc
CHANNEL = re.compile(r"-100[0-9]+")
TOKEN = re.compile(r"[0-9]+:[A-Za-z0-9_-]{15,}")

def check(condition, reason):
    if not condition:
        raise ValueError(reason)

def iso(value):
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    check(dt.utcoffset() is not None, "publish_at requires an explicit time zone")
    return dt.astimezone(UTC)

def load(path):
    raw = json.loads(path.read_text(encoding="utf-8"))
    chat = raw["chat_id"]
    check(isinstance(chat, str) and CHANNEL.fullmatch(chat), "Use the target channel's numeric ID")
    at = iso(raw["publish_at"])
    caption = raw["text"]
    check(isinstance(caption, str) and caption.strip(), "Caption is required")
    files = raw.get("images", [])
    check(isinstance(files, list) and len(files) <= 10, "Expected 0 to 10 photos")
    check(len(caption.encode("utf-16-le")) // 2 <= (1024 if files else 4096), "Text/caption exceeds the Telegram limit")
    photos = []
    root = path.parent.resolve()
    for item in files:
        p = (root / item).resolve()
        check(p.is_relative_to(root) and p.is_file(), "Photos must be files inside the private job directory")
        check(p.suffix.lower() in {".jpeg", ".jpg", ".png"}, "Expected JPG or PNG")
        check(p.stat().st_size <= 10_000_000, "Photo exceeds 10 MB")
        data = p.read_bytes()
        mime = "image/png" if p.suffix.lower() == ".png" else "image/jpeg"
        magic = b"\x89PNG\r\n\x1a\n" if mime == "image/png" else b"\xff\xd8\xff"
        check(data.startswith(magic), "Photo bytes do not match extension")
        photos.append((mime, data))
    doc = {"v": 1, "chat_id": chat, "publish_at": at.isoformat(), "text": caption,
           "images": [[mime, hashlib.sha256(data).hexdigest()] for mime, data in photos]}
    digest = hashlib.sha256(json.dumps(doc, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
    return doc, at, photos, digest, raw.get("approved_sha256", "")

class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def api(token, method, payload, photos=()):
    url = "https://api.telegram.org/bot" + token + "/" + method
    if not photos:
        body = json.dumps(payload, ensure_ascii=False).encode()
        content_type = "application/json"
    else:
        boundary = uuid4().hex
        chunks = []
        for key, val in payload.items():
            chunks.append((f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{val}\r\n').encode())
        for name, (mime, data) in photos:
            ext = "png" if mime == "image/png" else "jpg"
            chunks += [f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; filename="{name}.{ext}"\r\nContent-Type: {mime}\r\n\r\n'.encode(), data, b"\r\n"]
        body = b"".join(chunks + [f"--{boundary}--\r\n".encode()])
        content_type = f"multipart/form-data; boundary={boundary}"
    req = request.Request(url, data=body, headers={"Content-Type": content_type}, method="POST")
    try:
        with request.build_opener(NoRedirect()).open(req, timeout=25) as resp:
            doc = json.load(resp)
    except error.HTTPError as exc:
        raise RuntimeError(f"Telegram HTTP {exc.code}") from None
    except Exception:
        raise RuntimeError("Telegram request did not return a usable response") from None
    if doc.get("ok") is not True:
        raise RuntimeError("Telegram did not accept this request")
    return doc["result"]

def preflight(call, chat):
    me = call("getMe", {})
    info = call("getChat", {"chat_id": chat})
    check(info.get("type") == "channel" and str(info.get("id")) == chat, "Destination is not the verified channel")
    member = call("getChatMember", {"chat_id": chat, "user_id": me["id"]})
    check(member.get("status") == "administrator" and member.get("can_post_messages") is True,
          "Bot must have the channel's Post Messages permission")
    return {"chat_id": chat, "channel": info.get("title"), "bot": me.get("username")}

def post(call, doc, photos):
    chat, caption = doc["chat_id"], doc["text"]
    if not photos:
        res = call("sendMessage", {"chat_id": chat, "text": caption})
    elif len(photos) == 1:
        res = call("sendPhoto", {"chat_id": chat, "caption": caption}, [("photo", photos[0])])
    else:
        album = [{"type":"photo","media":f"attach://image{i}"} for i in range(len(photos))]
        album[0]["caption"] = caption
        res = call("sendMediaGroup", {"chat_id":chat, "media":json.dumps(album, ensure_ascii=False)},
                   [(f"image{i}", photo) for i, photo in enumerate(photos)])
    return [x["message_id"] for x in (res if isinstance(res, list) else [res])]

def run(path, live=False, verify=False, db=None, env=os.environ, now=None, transport=api):
    doc, at, photos, digest, approved = load(path)
    if not live and not verify:
        return {"state":"dry_run", "sha256":digest, "job":doc}
    token = env.get("TELEGRAM_BOT_TOKEN", "")
    target = env.get("TELEGRAM_TEST_CHANNEL_ID", "")
    check(target == doc["chat_id"], "Job must match TELEGRAM_TEST_CHANNEL_ID")
    check(isinstance(token, str) and TOKEN.fullmatch(token), "Set a new bot token in the private runtime secret")
    call = lambda method, payload, parts=(): transport(token, method, payload, parts)
    if verify:
        return {"state":"verified_no_post", **preflight(call, target)}
    check(env.get("ENABLE_TELEGRAM_TEST_PUBLISH") == "1", "Live test requires an explicit runtime enable flag")
    check(isinstance(approved, str) and hmac.compare_digest(approved, digest), "Exact job content and schedule must be approved")
    now = now or datetime.now(UTC)
    if now < at:
        return {"state":"not_due"}
    check(now - at <= timedelta(hours=1), "Expired job. Review a new time instead of sending late")
    check(db is not None, "Live test requires a persistent local ledger")
    db.execute("CREATE TABLE IF NOT EXISTS delivery(digest TEXT PRIMARY KEY, status TEXT NOT NULL, message_ids TEXT)")
    prior = db.execute("SELECT status, message_ids FROM delivery WHERE digest = ?", (digest,)).fetchone()
    if prior:
        return {"state":prior[0], "message_ids":json.loads(prior[1]) if prior[1] else []}
    preflight(call, target)
    cursor = db.execute("INSERT OR IGNORE INTO delivery VALUES (?, 'needs_review', NULL)", (digest,))
    db.commit()
    if not cursor.rowcount:
        return {"state":"already_claimed"}
    # Reserve before calling Telegram. A crash/network ambiguity never causes automatic duplication.
    try:
        message_ids = post(call, doc, photos)
    except Exception:
        raise RuntimeError("Delivery needs human review in the channel; automatic retry blocked") from None
    db.execute("UPDATE delivery SET status='sent', message_ids=? WHERE digest=?", (json.dumps(message_ids), digest))
    db.commit()
    return {"state":"sent", "message_ids":message_ids}

def main():
    p = argparse.ArgumentParser(description="Approval-gated private Telegram publication worker")
    p.add_argument("job", type=Path)
    modes = p.add_mutually_exclusive_group()
    modes.add_argument("--verify", action="store_true")
    modes.add_argument("--live-test", action="store_true")
    p.add_argument("--ledger", type=Path)
    args = p.parse_args()
    try:
        check(not args.live_test or (args.ledger is not None and str(args.ledger) != ":memory:"), "Specify a persistent --ledger")
        if args.live_test:
            with sqlite3.connect(args.ledger) as db:
                result = run(args.job, live=True, db=db)
        else:
            result = run(args.job, verify=args.verify)
        print(json.dumps(result, ensure_ascii=False))
    except (ValueError, RuntimeError, TypeError, KeyError, AttributeError, OSError, sqlite3.Error) as exc:
        if type(exc) not in (ValueError, RuntimeError):
            print("Publication setup failed. Check the private configuration.", file=sys.stderr)
        else:
            print(str(exc), file=sys.stderr)
        return 1
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
