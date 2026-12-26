CREATE TABLE IF NOT EXISTS submissions (
 hash TEXT PRIMARY KEY, app_id TEXT NOT NULL, package TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','rejected','published')),
 created INTEGER NOT NULL DEFAULT(unixepoch())
);
CREATE INDEX IF NOT EXISTS submissions_status_created ON submissions(status,created);
CREATE TABLE IF NOT EXISTS daily_limits (
 kind TEXT NOT NULL, identity TEXT NOT NULL, day TEXT NOT NULL, used INTEGER NOT NULL,
 PRIMARY KEY(kind,identity,day)
);
