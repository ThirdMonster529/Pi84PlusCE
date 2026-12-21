"""Private on-device SQLite storage. Only completed exchanges are committed."""
import os
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

PAGE_SIZE = 6
LIST_SIZE = 6
PART_SIZE = 2800
MAX_ID = 0xffffffff


class History:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_CREAT | os.O_RDWR, 0o600)
        os.close(fd)
        self.path.chmod(0o600)
        with self.db() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS chats (
                id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
                updated REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT, chat INTEGER NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
                role INTEGER NOT NULL, body TEXT NOT NULL, photo BLOB);
            CREATE INDEX IF NOT EXISTS messages_chat ON messages(chat,id);
            CREATE TABLE IF NOT EXISTS parts (
                id INTEGER PRIMARY KEY AUTOINCREMENT, chat INTEGER NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
                message INTEGER NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
                role INTEGER NOT NULL, photo INTEGER NOT NULL, body TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS parts_chat ON parts(chat,id);
            CREATE TABLE IF NOT EXISTS state (key TEXT PRIMARY KEY, value INTEGER);
            CREATE TABLE IF NOT EXISTS usage (
                id INTEGER PRIMARY KEY, model TEXT NOT NULL, time REAL NOT NULL,
                input INTEGER NOT NULL, output INTEGER NOT NULL, exact INTEGER NOT NULL);
            CREATE INDEX IF NOT EXISTS usage_model_time ON usage(model,time);
            CREATE TABLE IF NOT EXISTS cooldown (model TEXT PRIMARY KEY, until REAL NOT NULL);
            """)

    @contextmanager
    def db(self):
        db = sqlite3.connect(self.path, timeout=8)
        db.execute("PRAGMA foreign_keys=ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def _set_current(self, db, chat):
        db.execute("INSERT OR REPLACE INTO state VALUES('current',?)", (chat,))

    def _new(self, db, title="New conversation"):
        chat = db.execute("INSERT INTO chats(title,updated) VALUES(?,?)", (title[:40], time.time())).lastrowid
        self._set_current(db, chat)
        return chat

    def current(self):
        with self.db() as db:
            row = db.execute("SELECT chats.id FROM state JOIN chats ON chats.id=state.value WHERE state.key='current'").fetchone()
            return row[0] if row else self._new(db)

    def new(self):
        with self.db() as db:
            return self._new(db)

    def select(self, chat):
        with self.db() as db:
            if not db.execute("SELECT 1 FROM chats WHERE id=?", (chat,)).fetchone():
                raise ValueError("Conversation not found.")
            self._set_current(db, chat)

    def list(self, page):
        with self.db() as db:
            rows = db.execute("""SELECT c.id,c.title,(SELECT COUNT(*) FROM messages m WHERE m.chat=c.id)
                FROM chats c ORDER BY c.updated DESC,c.id DESC LIMIT ? OFFSET ?""", (LIST_SIZE+1, page*LIST_SIZE)).fetchall()
            return rows[:LIST_SIZE], len(rows)>LIST_SIZE

    def rename(self, chat, title):
        title = " ".join(title.split()).strip()[:40]
        if not title:
            raise ValueError("Enter a conversation name.")
        with self.db() as db:
            if not db.execute("UPDATE chats SET title=? WHERE id=?", (title,chat)).rowcount:
                raise ValueError("Conversation not found.")

    def delete(self, chat):
        with self.db() as db:
            db.execute("DELETE FROM chats WHERE id=?", (chat,))
            db.execute("DELETE FROM state WHERE key='current' AND value=?", (chat,))

    def title(self, chat):
        with self.db() as db:
            row=db.execute("SELECT title FROM chats WHERE id=?", (chat,)).fetchone()
            if not row: raise ValueError("Conversation not found.")
            return row[0]

    def _add(self, db, chat, role, body, photo=None):
        msg=db.execute("INSERT INTO messages(chat,role,body,photo) VALUES(?,?,?,?)", (chat,role,body,photo)).lastrowid
        text=("[Photo] " if photo else "")+body
        # A long reply becomes several scrolling bubbles rather than losing text.
        for offset in range(0,max(1,len(text)),PART_SIZE):
            db.execute("INSERT INTO parts(chat,message,role,photo,body) VALUES(?,?,?,?,?)",
                       (chat,msg,role,int(bool(photo)),text[offset:offset+PART_SIZE]))
        return msg

    def page(self, chat, page):
        with self.db() as db:
            rows=db.execute("""SELECT message,role,photo,body FROM parts WHERE chat=?
                ORDER BY id DESC LIMIT ? OFFSET ?""",(chat,PAGE_SIZE+1,page*PAGE_SIZE)).fetchall()
            return list(reversed(rows[:PAGE_SIZE])),len(rows)>PAGE_SIZE

    def context(self, chat, before=None):
        with self.db() as db:
            rows=db.execute("""SELECT role,body,photo IS NOT NULL FROM messages
                WHERE chat=? AND id<? ORDER BY id DESC LIMIT 12""",
                (chat,before if before else MAX_ID+1)).fetchall()
        # Bound historical context to 4500 ASCII chars, prioritizing recent complete exchanges.
        result=[]; remaining=4500
        for role,body,photo in reversed(rows):
            result.append(dict(role="assistant" if role else "user",content=("[Photo] " if photo else "")+body))
        while len(result)>2 and sum(len(x["content"]) for x in result)>remaining:
            del result[:2]
        if len(result)==2 and sum(len(x["content"]) for x in result)>remaining:
            result[0]["content"]=result[0]["content"][:min(remaining//2,len(result[0]["content"]))]
            result[1]["content"]=result[1]["content"][:remaining-len(result[0]["content"])]
        return [x for x in result if x["content"]]

    def editable(self, chat, message):
        with self.db() as db:
            row=db.execute("SELECT body,photo FROM messages WHERE chat=? AND id=? AND role=0",(chat,message)).fetchone()
            if not row: raise ValueError("Select an original user message.")
            return row

    def append(self, chat, prompt, answer, photo=None, before=None):
        with self.db() as db:
            if before is not None:
                original=chat
                title=db.execute("SELECT title FROM chats WHERE id=?",(original,)).fetchone()
                if not title: raise ValueError("Conversation not found.")
                chat=self._new(db,("Edit: "+title[0])[:40])
                for role,body,pic in db.execute("SELECT role,body,photo FROM messages WHERE chat=? AND id<? ORDER BY id",(original,before)):
                    self._add(db,chat,role,body,pic)
            self._add(db,chat,0,prompt or "Describe this photo.",photo)
            self._add(db,chat,1,answer)
            title=" ".join((prompt or "Photo conversation").split())[:40] or "Conversation"
            db.execute("""UPDATE chats SET updated=?,title=CASE WHEN title='New conversation' THEN ? ELSE title END
                WHERE id=?""",(time.time(),title,chat))
            self._set_current(db,chat)
            return chat

    def photo(self, chat, message):
        with self.db() as db:
            row=db.execute("SELECT photo FROM messages WHERE chat=? AND id=?",(chat,message)).fetchone()
            return row[0] if row else None

    def record(self,model,inp,out,exact):
        with self.db() as db:
            now=time.time()
            db.execute("DELETE FROM usage WHERE time<?",(now-172800,))
            db.execute("INSERT INTO usage(model,time,input,output,exact) VALUES(?,?,?,?,?)",
                       (model,now,max(0,inp),max(0,out),int(exact)))

    def usage(self,model):
        now=time.time()
        with self.db() as db:
            def totals(since):
                return db.execute("""SELECT COUNT(*),COALESCE(SUM(input+output),0),COALESCE(MIN(exact),1)
                    FROM usage WHERE model=? AND time>=?""",(model,since)).fetchone()
            minute=totals(now-60); day=totals(now-86400)
            last=db.execute("SELECT input,output,exact FROM usage WHERE model=? ORDER BY id DESC LIMIT 1",(model,)).fetchone() or (0,0,0)
            end=db.execute("SELECT until FROM cooldown WHERE model=?",(model,)).fetchone()
            return minute,day,last,max(0, int((end[0] if end else now)-now+0.999))

    def retry(self,model,seconds):
        if seconds:
            with self.db() as db:
                db.execute("INSERT OR REPLACE INTO cooldown VALUES(?,?)",(model,time.time()+seconds))
