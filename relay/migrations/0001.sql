CREATE TABLE devices (
  id TEXT PRIMARY KEY,
  pc TEXT NOT NULL UNIQUE,
  mobile TEXT NOT NULL UNIQUE,
  ticket TEXT UNIQUE,
  envelope TEXT,
  deadline INTEGER NOT NULL
);
CREATE INDEX pending ON devices(deadline) WHERE ticket IS NOT NULL;
CREATE TABLE messages (
  device TEXT NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
  mid TEXT NOT NULL,
  body TEXT,
  receipt TEXT,
  expires INTEGER NOT NULL,
  PRIMARY KEY(device,mid)
);
CREATE INDEX cleanup ON messages(expires);
CREATE INDEX inbox ON messages(device,expires) WHERE receipt IS NULL;
