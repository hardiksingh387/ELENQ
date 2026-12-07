"""SQLite persistence. All ownership/quota/state checks happen in transactions.

Use one database on local disk (not a network share). No credentials enter chat state.
"""
import hashlib
import json
import secrets
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
 id TEXT PRIMARY KEY, email TEXT UNIQUE, password_hash TEXT, plan TEXT NOT NULL,
 created REAL NOT NULL, disabled INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS sessions (
 token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id),
 csrf TEXT NOT NULL, expires REAL NOT NULL);
CREATE TABLE IF NOT EXISTS chats (
 id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id),
 title TEXT NOT NULL, created REAL NOT NULL, updated REAL NOT NULL);
CREATE TABLE IF NOT EXISTS messages (
 id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
 role TEXT NOT NULL, content TEXT NOT NULL, result TEXT, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS usage_daily (
 user_id TEXT NOT NULL, day TEXT NOT NULL, requests INTEGER NOT NULL DEFAULT 0,
 calls INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(user_id,day));
CREATE TABLE IF NOT EXISTS requests (
 id TEXT PRIMARY KEY, user_id TEXT NOT NULL, chat_id TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
 status TEXT NOT NULL, calls INTEGER NOT NULL DEFAULT 0, max_calls INTEGER NOT NULL,
 created REAL NOT NULL, deadline REAL NOT NULL, token_hash TEXT UNIQUE, state TEXT, result TEXT);
CREATE TABLE IF NOT EXISTS connections (
 user_id TEXT NOT NULL, provider TEXT NOT NULL, encrypted_key TEXT NOT NULL,
 enabled INTEGER NOT NULL DEFAULT 1, updated REAL NOT NULL, PRIMARY KEY(user_id,provider));
CREATE TABLE IF NOT EXISTS api_tokens (
 id TEXT PRIMARY KEY, user_id TEXT NOT NULL, token_hash TEXT UNIQUE NOT NULL,
 label TEXT NOT NULL, expires REAL NOT NULL, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS rate_events (
 bucket TEXT NOT NULL, occurred REAL NOT NULL);
CREATE INDEX IF NOT EXISTS messages_chat ON messages(chat_id,id);
CREATE INDEX IF NOT EXISTS requests_user ON requests(user_id,created);
CREATE INDEX IF NOT EXISTS rate_bucket ON rate_events(bucket,occurred);
PRAGMA user_version=1;
"""


def digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def new_id():
    return secrets.token_urlsafe(24)


def utc_day():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


class StoreError(ValueError):
    pass


class QuotaExceeded(StoreError):
    def __init__(self, message, code="quota"):
        super().__init__(message)
        self.code = code


class Store:
    def __init__(self, path):
        self.path = str(Path(path).resolve())
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with self.db() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(SCHEMA)

    @contextmanager
    def db(self, write=False):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            if write:
                db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def session(self, token):
        if not token or len(token) > 128:
            return None
        with self.db() as db:
            row = db.execute("SELECT u.*,s.csrf FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token_hash=? AND s.expires>? AND u.disabled=0", (digest(token), time.time())).fetchone()
            return dict(row) if row else None

    def new_session(self, user_id=None):
        token, csrf = new_id(), new_id()
        with self.db(True) as db:
            db.execute("DELETE FROM sessions WHERE expires<?", (time.time(),))
            if user_id is None:
                user_id = new_id()
                db.execute("INSERT INTO users(id,plan,created) VALUES(?,?,?)", (user_id,"guest",time.time()))
            db.execute("INSERT INTO sessions VALUES(?,?,?,?)", (digest(token),user_id,csrf,time.time()+7*86400))
        return token, self.session(token)

    def revoke_session(self, token):
        with self.db(True) as db:
            db.execute("DELETE FROM sessions WHERE token_hash=?", (digest(token),))

    def register(self, user, email, password_hash):
        with self.db(True) as db:
            if user["plan"] == "guest":
                db.execute("UPDATE users SET email=?,password_hash=?,plan='free' WHERE id=?", (email,password_hash,user["id"]))
                return user["id"]
            raise StoreError("Sign out before creating another account.")

    def find_user(self, email):
        with self.db() as db:
            row = db.execute("SELECT * FROM users WHERE email=? AND disabled=0",(email,)).fetchone()
            return dict(row) if row else None

    def rate_limit(self, bucket, limit, seconds=60):
        with self.db(True) as db:
            now = time.time()
            db.execute("DELETE FROM rate_events WHERE occurred<?",(now-3600,))
            count = db.execute("SELECT count(*) FROM rate_events WHERE bucket=? AND occurred>?",(bucket,now-seconds)).fetchone()[0]
            if count >= limit:
                raise QuotaExceeded("Too many attempts. Please wait before trying again.")
            db.execute("INSERT INTO rate_events VALUES(?,?)",(bucket,now))

    def usage(self, user_id):
        with self.db() as db:
            row = db.execute("SELECT requests,calls FROM usage_daily WHERE user_id=? AND day=?",(user_id,utc_day())).fetchone()
            return dict(row) if row else {"requests":0,"calls":0}

    def create_chat(self, user_id, title="New chat"):
        chat_id, now = new_id(), time.time()
        with self.db(True) as db:
            db.execute("INSERT INTO chats VALUES(?,?,?,?,?)", (chat_id,user_id,title[:100],now,now))
        return chat_id

    def chats(self, user_id):
        with self.db() as db:
            return [dict(x) for x in db.execute("SELECT id,title,updated FROM chats WHERE user_id=? ORDER BY updated DESC LIMIT 100",(user_id,))]

    def history(self, user_id, chat_id, limit=100):
        with self.db() as db:
            if not db.execute("SELECT 1 FROM chats WHERE id=? AND user_id=?",(chat_id,user_id)).fetchone():
                raise StoreError("Chat not found.")
            rows = db.execute("SELECT role,content,result FROM messages WHERE chat_id=? ORDER BY id DESC LIMIT ?",(chat_id,limit)).fetchall()
            return [{"role":r["role"],"content":r["content"],"result":json.loads(r["result"]) if r["result"] else None} for r in reversed(rows)]

    def import_history(self, user_id, history):
        chat_id = self.create_chat(user_id,"Imported local conversation")
        with self.db(True) as db:
            for item in history:
                db.execute("INSERT INTO messages(chat_id,role,content,created) VALUES(?,?,?,?)",(chat_id,item["role"],item["content"],time.time()))
        return chat_id

    def delete_chat(self, user_id, chat_id):
        with self.db(True) as db:
            if db.execute("SELECT 1 FROM requests WHERE chat_id=? AND user_id=? AND status IN ('running','pending') AND deadline>=?",
                          (chat_id,user_id,time.time()-60)).fetchone():
                raise StoreError("Wait for the current request to finish before deleting this chat.")
            db.execute("DELETE FROM chats WHERE id=? AND user_id=?",(chat_id,user_id))

    def begin_request(self, user_id, chat_id, question, deadline, entitlement, max_calls):
        request_id, day, now = new_id(), utc_day(), time.time()
        with self.db(True) as db:
            if not db.execute("SELECT 1 FROM chats WHERE id=? AND user_id=?",(chat_id,user_id)).fetchone():
                raise StoreError("Chat not found.")
            # Crashed/abandoned work cannot permanently hold the concurrency allowance.
            db.execute("UPDATE requests SET status='expired',state=NULL,token_hash=NULL WHERE status IN ('running','pending') AND deadline<?",(now-60,))
            if db.execute("SELECT 1 FROM requests WHERE chat_id=? AND status IN ('running','pending')",(chat_id,)).fetchone():
                raise QuotaExceeded("This chat already has a request in progress. Wait for it to finish.")
            active = db.execute("SELECT count(*) FROM requests WHERE user_id=? AND status IN ('running','pending')",(user_id,)).fetchone()[0]
            if active >= 2:
                raise QuotaExceeded("Two requests are already in progress.")
            db.execute("INSERT OR IGNORE INTO usage_daily(user_id,day) VALUES(?,?)",(user_id,day))
            used = db.execute("SELECT requests FROM usage_daily WHERE user_id=? AND day=?",(user_id,day)).fetchone()[0]
            if used >= entitlement.requests_per_day:
                raise QuotaExceeded("Daily request allowance reached. It resets at 00:00 UTC.")
            db.execute("UPDATE usage_daily SET requests=requests+1 WHERE user_id=? AND day=?",(user_id,day))
            db.execute("INSERT INTO requests(id,user_id,chat_id,status,max_calls,created,deadline) VALUES(?,?,?,'running',?,?,?)",(request_id,user_id,chat_id,max_calls,now,deadline))
            db.execute("INSERT INTO messages(chat_id,role,content,created) VALUES(?,'user',?,?)",(chat_id,question,now))
            db.execute("UPDATE chats SET updated=? WHERE id=?",(now,chat_id))
        return request_id

    def ensure_remote_allowance(self, user_id, daily_limit):
        if self.usage(user_id)["calls"] >= daily_limit:
            raise QuotaExceeded("Daily model-call allowance reached. It resets at 00:00 UTC. View usage in Account / Chats.", "daily_call_limit")

    def count_call(self, request_id, user_id, daily_limit):
        with self.db(True) as db:
            row = db.execute("SELECT calls,max_calls,deadline,status FROM requests WHERE id=? AND user_id=?",(request_id,user_id)).fetchone()
            if not row or row["status"] != "running" or time.time() >= row["deadline"]:
                raise QuotaExceeded("Request deadline reached.", "deadline")
            if row["calls"] >= row["max_calls"]:
                raise QuotaExceeded("Request model-call budget reached.", "request_call_limit")
            day = utc_day()
            db.execute("INSERT OR IGNORE INTO usage_daily(user_id,day) VALUES(?,?)",(user_id,day))
            used = db.execute("SELECT calls FROM usage_daily WHERE user_id=? AND day=?",(user_id,day)).fetchone()[0]
            if used >= daily_limit:
                raise QuotaExceeded("Daily model-call allowance reached. It resets at 00:00 UTC. View usage in Account / Chats.", "daily_call_limit")
            db.execute("UPDATE requests SET calls=calls+1 WHERE id=?",(request_id,))
            db.execute("UPDATE usage_daily SET calls=calls+1 WHERE user_id=? AND day=?",(user_id,day))

    def save_state(self, request_id, user_id, state):
        token = new_id()
        encoded = json.dumps(state,ensure_ascii=False,allow_nan=False)
        if len(encoded) > 900000:
            raise StoreError("Council state exceeded the storage limit.")
        with self.db(True) as db:
            updated = db.execute("UPDATE requests SET state=?,token_hash=?,status='pending' WHERE id=? AND user_id=? AND status='running'",(encoded,digest(token),request_id,user_id)).rowcount
            if not updated:
                raise StoreError("Council request is no longer active.")
        return token

    def claim_state(self, user_id, token):
        with self.db(True) as db:
            row = db.execute("SELECT * FROM requests WHERE user_id=? AND token_hash=? AND status='pending'",(user_id,digest(token))).fetchone()
            if not row or row["deadline"] + 60 < time.time():
                raise StoreError("Council token is invalid, expired, already used or belongs to another user.")
            db.execute("UPDATE requests SET token_hash=NULL,status='running' WHERE id=?",(row["id"],))
            return row["id"], row["chat_id"], json.loads(row["state"])

    def finish(self, request_id, user_id, result):
        with self.db(True) as db:
            row = db.execute("SELECT chat_id,status FROM requests WHERE id=? AND user_id=?",(request_id,user_id)).fetchone()
            if not row or row["status"] != "running":
                raise StoreError("Request is no longer active.")
            result["chat_id"] = row["chat_id"]
            result["request_id"] = request_id
            encoded = json.dumps(result,ensure_ascii=False,allow_nan=False)
            db.execute("UPDATE requests SET result=?,state=NULL,token_hash=NULL,status='completed' WHERE id=?",(encoded,request_id))
            db.execute("INSERT INTO messages(chat_id,role,content,result,created) VALUES(?,'assistant',?,?,?)",(row["chat_id"],result["final_answer"],encoded,time.time()))
            db.execute("UPDATE chats SET updated=? WHERE id=?",(time.time(),row["chat_id"]))
        return result

    def fail(self, request_id, user_id, result=None):
        """Persist only a safe public failure so a later retry can recover its request."""
        with self.db(True) as db:
            row = db.execute("SELECT chat_id,status FROM requests WHERE id=? AND user_id=?",(request_id,user_id)).fetchone()
            if not row or row["status"] not in ("running","pending"):
                return None
            encoded = None
            if result is not None:
                result = dict(result,chat_id=row["chat_id"],request_id=request_id)
                encoded = json.dumps(result,ensure_ascii=False,allow_nan=False)
                db.execute("INSERT INTO messages(chat_id,role,content,result,created) VALUES(?,'assistant',?,?,?)",
                           (row["chat_id"],result["final_answer"],encoded,time.time()))
                db.execute("UPDATE chats SET updated=? WHERE id=?",(time.time(),row["chat_id"]))
            db.execute("UPDATE requests SET status='failed',state=NULL,token_hash=NULL,result=? WHERE id=?",(encoded,request_id))
            return result

    def connections(self, user_id):
        with self.db() as db:
            return [dict(x) for x in db.execute("SELECT provider,enabled,updated FROM connections WHERE user_id=?",(user_id,))]

    def put_connection(self, user_id, provider, encrypted):
        with self.db(True) as db:
            db.execute("INSERT INTO connections VALUES(?,?,?,1,?) ON CONFLICT(user_id,provider) DO UPDATE SET encrypted_key=excluded.encrypted_key,enabled=1,updated=excluded.updated",(user_id,provider,encrypted,time.time()))

    def remove_connection(self, user_id, provider):
        with self.db(True) as db:
            db.execute("DELETE FROM connections WHERE user_id=? AND provider=?",(user_id,provider))

    def encrypted_connections(self, user_id):
        with self.db() as db:
            return {r["provider"]:r["encrypted_key"] for r in db.execute("SELECT provider,encrypted_key FROM connections WHERE user_id=? AND enabled=1",(user_id,))}

    def create_api_token(self, user_id, label):
        token, token_id = new_id()+new_id(), new_id()
        with self.db(True) as db:
            count = db.execute("SELECT count(*) FROM api_tokens WHERE user_id=? AND expires>?",(user_id,time.time())).fetchone()[0]
            if count >= 5:
                raise StoreError("At most five active API tokens are allowed.")
            db.execute("INSERT INTO api_tokens VALUES(?,?,?,?,?,?)",(token_id,user_id,digest(token),label,time.time()+90*86400,time.time()))
        return {"id":token_id,"token":token,"expires_in_days":90}

    def api_user(self, token):
        if not token or len(token)>128:
            return None
        with self.db() as db:
            row = db.execute("SELECT u.* FROM users u JOIN api_tokens a ON a.user_id=u.id WHERE a.token_hash=? AND a.expires>? AND u.disabled=0",(digest(token),time.time())).fetchone()
            return dict(row) if row else None

    def api_tokens(self, user_id):
        with self.db() as db:
            return [dict(r) for r in db.execute("SELECT id,label,expires FROM api_tokens WHERE user_id=?",(user_id,))]

    def revoke_api_token(self, user_id, token_id):
        with self.db(True) as db:
            db.execute("DELETE FROM api_tokens WHERE id=? AND user_id=?",(token_id,user_id))
