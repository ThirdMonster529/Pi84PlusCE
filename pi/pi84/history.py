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
            CREATE TABLE IF NOT EXISTS provider_quota (
                model TEXT PRIMARY KEY, time REAL NOT NULL,
                req INTEGER, req_limit INTEGER, tok INTEGER, tok_limit INTEGER);
            CREATE TABLE IF NOT EXISTS favorites (
                id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, body TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS photos_chat ON messages(chat,id) WHERE photo IS NOT NULL;
            """)
            # In-place migration: preserve the existing most-recent order on
            # first upgrade. Nullable position also permits older Pi runtimes
            # to create chats during an OTA rollback; those chats are placed
            # at the top the next time this runtime opens the database.
            db.execute("BEGIN IMMEDIATE")
            columns = {row[1] for row in db.execute("PRAGMA table_info(chats)")}
            if "position" not in columns:
                db.execute("ALTER TABLE chats ADD COLUMN position INTEGER")
            if "custom_title" not in columns:
                db.execute("ALTER TABLE chats ADD COLUMN custom_title INTEGER NOT NULL DEFAULT 0")
            self._rank_unplaced(db)
            db.execute("CREATE INDEX IF NOT EXISTS chats_position ON chats(position,id)")

    @staticmethod
    def _rank_unplaced(db):
        rows = db.execute("SELECT id FROM chats WHERE position IS NULL ORDER BY updated DESC,id DESC").fetchall()
        if rows:
            first = db.execute("SELECT COALESCE(MIN(position),0) FROM chats").fetchone()[0]
            db.executemany("UPDATE chats SET position=? WHERE id=?",
                           ((first-len(rows)+i, row[0]) for i,row in enumerate(rows)))

    @contextmanager
    def db(self):
        db = sqlite3.connect(self.path, timeout=8)
        db.execute("PRAGMA foreign_keys=ON")
        # EXTRA provides directory synchronization for rollback journals.
        # SQLite treats it like FULL when a database is already in WAL mode.
        db.execute("PRAGMA synchronous=EXTRA")
        try:
            with db:
                yield db
        finally:
            db.close()

    def _set_current(self, db, chat):
        db.execute("INSERT OR REPLACE INTO state VALUES('current',?)", (chat,))

    def _new(self, db, title="New conversation"):
        # New conversations appear at the top; subsequent messages never
        # disturb a user's manually chosen arrangement.
        chat = db.execute("""INSERT INTO chats(title,updated,position)
            VALUES(?,?,(SELECT COALESCE(MIN(position),0)-1 FROM chats))""",
            (title[:40], time.time())).lastrowid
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
                FROM chats c ORDER BY c.position,c.id LIMIT ? OFFSET ?""", (LIST_SIZE+1, page*LIST_SIZE)).fetchall()
            return rows[:LIST_SIZE], len(rows)>LIST_SIZE

    def move(self, chat, index, commit=False):
        """Preview or atomically commit a move to a zero-based global index.

        The source ID is stable. Moving down across several pages is equivalent
        to removing that ID and inserting it once at the chosen destination.
        No changes are made when previewing, so cancellation needs no undo.
        """
        with self.db() as db:
            if commit:
                db.execute("BEGIN IMMEDIATE")
            else:
                db.execute("BEGIN")
            ids = [row[0] for row in db.execute("SELECT id FROM chats ORDER BY position,id")]
            if chat not in ids:
                raise ValueError("Conversation not found.")
            if not 0 <= index < len(ids) or index // LIST_SIZE > 65535:
                raise ValueError("Cannot move beyond the conversation list.")
            ids.remove(chat)
            ids.insert(index,chat)
            if commit:
                db.executemany("UPDATE chats SET position=? WHERE id=?",
                               ((i,cid) for i,cid in enumerate(ids)))
            start = index // LIST_SIZE * LIST_SIZE
            page_ids = ids[start:start+LIST_SIZE]
            rows = [db.execute("""SELECT c.id,c.title,
                       (SELECT COUNT(*) FROM messages m WHERE m.chat=c.id)
                       FROM chats c WHERE c.id=?""", (cid,)).fetchone() for cid in page_ids]
            return rows, start+LIST_SIZE<len(ids)

    def rename(self, chat, title):
        title = " ".join(title.split()).strip()[:40]
        if not title:
            raise ValueError("Enter a conversation name.")
        with self.db() as db:
            if not db.execute("UPDATE chats SET title=?,custom_title=1 WHERE id=?", (title,chat)).rowcount:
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

    def append(self, chat, prompt, answer, photo=None, before=None, auto_titles=True):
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
            title=smart_title(prompt, bool(photo)) if auto_titles else "New conversation"
            db.execute("""UPDATE chats SET updated=?,title=CASE WHEN title='New conversation' AND custom_title=0 THEN ? ELSE title END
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

    def record_quota(self,model,values):
        if len(values)!=4:return
        with self.db() as db:
            db.execute("INSERT OR REPLACE INTO provider_quota VALUES(?,?,?,?,?,?)",
                       (model,time.time(),*values))

    def quota(self,model):
        with self.db() as db:
            row=db.execute("SELECT req,req_limit,tok,tok_limit,time FROM provider_quota WHERE model=?",(model,)).fetchone()
        if not row:return (None,None,None,None,None)
        return (*row[:4],max(0,int(time.time()-row[4])))

    def search(self, query, page=0):
        query=" ".join(query.split())[:100]
        if not query:return [],False
        with self.db() as db:
            rows=db.execute("""SELECT c.id,c.title,(SELECT COUNT(*) FROM messages m WHERE m.chat=c.id)
                FROM chats c WHERE instr(lower(c.title),lower(?))>0 OR EXISTS
                (SELECT 1 FROM messages m WHERE m.chat=c.id AND instr(lower(m.body),lower(?))>0)
                ORDER BY c.position,c.id LIMIT ? OFFSET ?""",(query,query,LIST_SIZE+1,page*LIST_SIZE)).fetchall()
        return rows[:LIST_SIZE], len(rows)>LIST_SIZE

    def photos(self,page=0):
        with self.db() as db:
            rows=db.execute("""SELECT m.chat,m.id,c.title,substr(m.body,1,80)
                FROM messages m JOIN chats c ON c.id=m.chat WHERE m.photo IS NOT NULL
                ORDER BY m.id DESC LIMIT ? OFFSET ?""",(LIST_SIZE+1,page*LIST_SIZE)).fetchall()
        return rows[:LIST_SIZE],len(rows)>LIST_SIZE

    def favorites(self,page=0):
        with self.db() as db:
            rows=db.execute("SELECT id,title,body FROM favorites ORDER BY id DESC LIMIT ? OFFSET ?",
                            (LIST_SIZE+1,page*LIST_SIZE)).fetchall()
        return rows[:LIST_SIZE],len(rows)>LIST_SIZE

    def favorite(self,fid):
        with self.db() as db:
            row=db.execute("SELECT title,body FROM favorites WHERE id=?",(fid,)).fetchone()
        if not row:raise ValueError("Favorite not found.")
        return row

    def save_favorite(self,title,body,fid=None):
        title=" ".join(title.split())[:40] or smart_title(body,False)
        body=body.strip()
        if not body or len(body)>480:raise ValueError("Favorite must contain 1-480 characters.")
        with self.db() as db:
            if fid is None:
                if db.execute("SELECT COUNT(*) FROM favorites").fetchone()[0]>=200:
                    raise ValueError("Favorite limit reached.")
                return db.execute("INSERT INTO favorites(title,body) VALUES(?,?)",(title,body)).lastrowid
            if not db.execute("UPDATE favorites SET title=?,body=? WHERE id=?",(title,body,fid)).rowcount:
                raise ValueError("Favorite not found.")
        return fid

    def delete_favorite(self,fid):
        with self.db() as db:
            db.execute("DELETE FROM favorites WHERE id=?",(fid,))

    def messages(self, chat, page=0):
        """Bound dashboard history pages; never select photo blobs."""
        with self.db() as db:
            rows=db.execute("""SELECT id,role,body,photo IS NOT NULL FROM messages WHERE chat=?
                ORDER BY id DESC LIMIT 13 OFFSET ?""",(chat,page*12)).fetchall()
        return list(reversed(rows[:12])),len(rows)>12

    def smart_context(self,chat,before=None,budget=4500):
        """Local extractive context: short excerpts from older user/AI pairs.
        Recent complete turns are prioritized. No extra API requests or writes."""
        budget=max(1200,min(12000,int(budget)))
        with self.db() as db:
            rows=db.execute("""SELECT role,substr(body,1,12000),photo IS NOT NULL FROM messages
                WHERE chat=? AND id<? ORDER BY id DESC LIMIT 60""",
                (chat,before if before else MAX_ID+1)).fetchall()
        all_rows=[dict(role="assistant" if role else "user",content=("[Photo] " if photo else "")+body)
                  for role,body,photo in reversed(rows)]
        reserve=min(800,budget//4)
        recent=all_rows[-12:]
        while len(recent)>2 and sum(len(x["content"]) for x in recent)>budget-reserve:
            recent=recent[2:]
        if len(recent)==2 and sum(len(x["content"]) for x in recent)>budget-reserve:
            # Avoid cutting a long user instruction by favoring the user's text.
            first=recent[0]["content"][:(budget-reserve)//2]
            recent=[dict(recent[0],content=first),dict(recent[1],content=recent[1]["content"][:budget-reserve-len(first)])]
        if len(recent)==1:recent=[dict(recent[0],content=recent[0]["content"][:budget-reserve])]
        earlier=all_rows[:len(all_rows)-len(recent)]
        if earlier:
            prefix="[Earlier chat excerpts, reference only; may be incomplete]\n"
            chunks=[]
            for item in earlier[-10:]:
                line=" ".join(item["content"].split())[:90]
                chunks.append(("AI: " if item["role"]=="assistant" else "User: ")+line)
            excerpt=(prefix+"\n".join(chunks))[:reserve]
            recent=[dict(role="user",content=excerpt)]+recent
        return recent

def smart_title(prompt,photo=False):
    import re
    text=" ".join((prompt or "").split()).strip()
    if not text:return "Photo conversation" if photo else "New conversation"
    # Deterministic title creation uses no tokens, and never overwrites renamed chats.
    text=re.sub(r"^(?:(?:hey|hi|please|okay|ok)[, !]+|(?:can|could|would) you (?:please )?)+","",text,flags=re.I)
    text=text.strip(" ?!.") or "Conversation"
    if photo:text="Photo: "+text
    if len(text)>40:
        short=text[:40]
        text=short.rsplit(" ",1)[0] if " " in short and len(short.rsplit(" ",1)[0])>15 else short
    return text[:1].upper()+text[1:]
