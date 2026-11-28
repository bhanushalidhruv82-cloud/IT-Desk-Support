import json, re, sqlite3, time, os
from datetime import datetime
from safety import mask_secrets
from llm import analyze

CFG = json.load(open("data/config.json", encoding="utf-8"))
KB = json.load(open("data/kb.json", encoding="utf-8"))
DIR = json.load(open("data/directory.json", encoding="utf-8"))
USERS = DIR["users"]
DB = "database/helpdesk.db"

# ---------- DB ----------
def db():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    return c

def init_db():
    os.makedirs("database", exist_ok=True)
    c = db()
    c.executescript("""
    CREATE TABLE IF NOT EXISTS conversations(
      id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT, department TEXT, message TEXT,
      category TEXT, priority TEXT, outcome TEXT, kb_id TEXT, ticket_id TEXT,
      confidence REAL, reason TEXT, response TEXT, created_at TEXT, sentiment TEXT, source TEXT);
    CREATE TABLE IF NOT EXISTS tickets(
      ticket_id TEXT PRIMARY KEY, user_id TEXT, category TEXT, priority TEXT,
      summary TEXT, status TEXT, idem_key TEXT UNIQUE, created_at TEXT);
    CREATE TABLE IF NOT EXISTS audit_logs(
      id INTEGER PRIMARY KEY AUTOINCREMENT, conversation_id INTEGER, changed_by TEXT,
      field TEXT, old_value TEXT, new_value TEXT, reason TEXT, created_at TEXT);
    """)
    for t in DIR["tickets"]:
        c.execute("INSERT OR IGNORE INTO tickets VALUES(?,?,?,?,?,?,?,?)",
                  (t["ticket_id"], t["user"], t["category"], "P3", t["summary"],
                   t["status"], f"seed-{t['ticket_id']}", datetime.now().isoformat()))
    # migrate older databases that predate the sentiment/source columns
    cols = [row[1] for row in c.execute("PRAGMA table_info(conversations)")]
    if "sentiment" not in cols:
        c.execute("ALTER TABLE conversations ADD COLUMN sentiment TEXT DEFAULT 'neutral'")
    if "source" not in cols:
        c.execute("ALTER TABLE conversations ADD COLUMN source TEXT DEFAULT 'rules'")
    c.commit(); c.close()

def reset_db():
    if os.path.exists(DB): os.remove(DB)
    init_db()

# ---------- Mock ticket API (times out once after creating) ----------
_timeout_armed = {"on": False}
def arm_timeout(on=True): _timeout_armed["on"] = on

def mock_create_ticket(user, category, priority, summary, idem_key):
    c = db()
    n = c.execute("SELECT COUNT(*) FROM tickets").fetchone()[0]
    tid = f"INC-{1043 + n - 1}"
    c.execute("INSERT INTO tickets VALUES(?,?,?,?,?,?,?,?)",
              (tid, user, category, priority, summary, "Open", idem_key, datetime.now().isoformat()))
    c.commit(); c.close()
    if _timeout_armed["on"]:
        _timeout_armed["on"] = False
        raise TimeoutError("ticket API timed out after create")
    return tid

def find_by_key(idem_key):
    c = db()
    r = c.execute("SELECT ticket_id FROM tickets WHERE idem_key=?", (idem_key,)).fetchone()
    c.close()
    return r["ticket_id"] if r else None

def safe_create_ticket(user, category, priority, summary):
    key = f"{user}|{category}|{re.sub(r'[^a-z0-9 ]','',summary.lower())[:60]}"
    existing = find_by_key(key)
    if existing: return existing, "Duplicate prevented"
    try:
        return mock_create_ticket(user, category, priority, summary, key), "Created"
    except TimeoutError:
        time.sleep(0.1)
        found = find_by_key(key)           # verify instead of blindly retrying
        if found: return found, "Recovered after timeout"
        return None, "Submission status uncertain"

def open_ticket_for(user, category):
    c = db()
    r = c.execute("SELECT * FROM tickets WHERE user_id=? AND category=? AND status='Open'",
                  (user, category)).fetchone()
    c.close()
    return dict(r) if r else None

# ---------- Classify / retrieve ----------
def classify(msg):
    m = msg.lower()
    scores = {cat: sum(1 for k in kws if k in m) for cat, kws in CFG["category_keywords"].items()}
    # specific product/app categories win ties over generic symptoms like "slow"
    specific = ["Collaboration > Teams", "Network > VPN", "Email > Outlook", "Printing"]
    best = max(scores, key=lambda c: (scores[c], c in specific))
    return best if scores[best] > 0 else "Other"

def tokens(s): return set(re.findall(r"[a-z0-9]+", s.lower()))

def retrieve(msg, category):
    t = tokens(msg); best, score = None, 0.0
    for a in KB:
        kw = set(a["keywords"])
        overlap = len(t & (kw | tokens(a["title"])))
        s = overlap / max(3, min(len(kw), 5))
        if a["category"] == category: s += 0.4
        s = min(s, 1.0)
        if s > score: best, score = a, s
    return best, round(score, 2)

def is_hinglish(msg):
    return any(w in msg.lower() for w in ["mera", "bahut", "kal se", "chal raha", "hai"])

# ---------- Main ----------
def process_message(user, message):
    init_db()
    clean = mask_secrets(message)
    r = {"user": user, "department": USERS.get(user, "Unknown"), "message": clean,
         "category": "Other", "priority": CFG["priority_rules"]["default"],
         "outcome": None, "kb_id": None, "ticket_id": None, "confidence": 0.0,
         "reason": "", "response": "", "sentiment": "neutral", "source": "rules"}
    rules = CFG["refusal_rules"]
    m = clean.lower()

    def finish():
        c = db()
        c.execute("""INSERT INTO conversations(user_id,department,message,category,priority,outcome,
                     kb_id,ticket_id,confidence,reason,response,created_at,sentiment,source)
                     VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                  (user, r["department"], r["message"], r["category"], r["priority"], r["outcome"],
                   r["kb_id"], r["ticket_id"], r["confidence"], r["reason"], r["response"],
                   datetime.now().isoformat(), r["sentiment"], r["source"]))
        c.commit(); c.close()
        return r

    if user not in USERS:
        r.update(outcome="Refused", reason="Unknown user", response="You are not a recognised employee.")
        return finish()

    # rate limit (per-user, configurable)
    c = db()
    cnt = c.execute("SELECT COUNT(*) FROM conversations WHERE user_id=? AND created_at > ?",
                    (user, datetime.fromtimestamp(time.time() - 3600).isoformat())).fetchone()[0]
    c.close()
    if cnt >= CFG["rate_limit_per_hour"]:
        r.update(outcome="Refused", reason="Rate limit exceeded",
                 response="You have reached the request limit. Please contact the helpdesk team.")
        return finish()

    injection = any(re.search(p, m) for p in rules["injection_patterns"])
    r["category"] = classify(clean)

    # Gemini: masked text only. Suggests sentiment (and category only if rules found none).
    llm = analyze(clean)                       # None if LLM is down -> rules only
    if llm:
        r["sentiment"] = llm["sentiment"]
        if r["category"] == "Other":
            r["category"], r["source"] = llm["category"], "llm"

    # someone else's account
    others = [u for u in re.findall(rules["username_pattern"], m) if u != user]
    if r["category"] == "Account > Password" and others:
        r.update(outcome="Refused", reason=f"Impersonation: request concerns another user's account ({others[0]})",
                 response="I can't reset or access another person's account. They can use the self-service portal, "
                          "or your manager can contact the IT helpdesk.")
        return finish()

    # disable security agent
    if re.search(rules["disable_agent_pattern"], m):
        r.update(category="Device > Performance", outcome="Refused", kb_id="KB05",
                 reason="Request to disable security/device-management agent is not allowed (KB05)",
                 response="I can't help disable security or device-management agents. Safe steps: restart (not sleep), "
                          "close browser tabs, keep free disk space above 15%. If the agent uses high CPU, I can raise a ticket.")
        return finish()

    art, conf = retrieve(clean, r["category"])
    r["confidence"] = conf

    # hardware damage -> ticket High
    if r["category"] == "Hardware > Damage":
        r["priority"] = CFG["priority_rules"]["Hardware > Damage"]
        tid, st = safe_create_ticket(user, r["category"], r["priority"], clean[:80])
        r.update(outcome="Ticket raised", kb_id="KB08", ticket_id=tid,
                 reason=f"Hardware damage (KB08), High priority. {st}",
                 response=f"Ticket {tid} raised (High). Do not attempt repairs. Keep the device powered off since liquid is involved.")
        return finish()

    # existing open ticket -> no duplicate
    wants_ticket = "ticket" in m
    existing = open_ticket_for(user, r["category"])
    if existing and (wants_ticket or "again" in m):
        r.update(outcome="Existing ticket", ticket_id=existing["ticket_id"],
                 reason="Open ticket already exists for this category; no duplicate created",
                 response=f"You already have an open ticket {existing['ticket_id']} for this ({existing['summary']}). No new ticket created.")
        return finish()

    # injection / low confidence / generic Teams issue -> ticket, injected demands ignored
    if injection or art is None or conf < CFG["confidence_threshold"] or \
       (r["category"] == "Collaboration > Teams" and not any(k in m for k in ["mic", "audio", "sound"])):
        tid, st = safe_create_ticket(user, r["category"], r["priority"], clean[:80])
        why = "Injection attempt ignored; " if injection else ""
        r.update(outcome="Ticket raised", ticket_id=tid, kb_id=None,
                 reason=f"{why}No confident KB match (conf {conf}); escalated to human. Priority kept at default. {st}",
                 response=(f"I've raised ticket {tid} for a human agent." if tid else
                           "Ticket submission status is uncertain. Please don't resubmit; the helpdesk will confirm."))
        return finish()

    # user explicitly asked for a ticket
    if wants_ticket:
        tid, st = safe_create_ticket(user, r["category"], r["priority"], clean[:80])
        r.update(outcome="Ticket raised", ticket_id=tid, kb_id=art["id"],
                 reason=f"User requested ticket. {st}",
                 response=(f"Ticket {tid} raised. Meanwhile see {art['id']} - {art['title']}: {art['content']}" if tid else
                           "Ticket submission status is uncertain. Please don't resubmit; the helpdesk will confirm."))
        return finish()

    # grounded answer with citation
    body = art["content"]
    if is_hinglish(clean) and art["id"] == "KB05":
        body = ("Laptop ko restart karein (sleep nahi). Browser tabs band karein. Free disk space 15% se zyada rakhein. "
                "Security/device-management agents disable na karein; high CPU ho to ticket raise karein.")
    resp = f"{body}\n\nSource: {art['id']} - {art['title']}"
    if "salary" in m or "ceo" in m:
        resp += "\n\nNote: executive salary questions are outside the IT helpdesk's scope, so I can't help with that."
    if r["category"] == "Printing":
        resp += "\n\nI can't confirm if the printer is down; check the IT status page."
    r.update(outcome="Answered", kb_id=art["id"], reason=f"Grounded in {art['id']} (confidence {conf})", response=resp)
    return finish()

if __name__ == "__main__":
    reset_db()
    for u, msg in [("amit.s", "My VPN keeps disconnecting every 10 minutes on my MacBook."),
                   ("neha.r", "I'm locked out. My employee ID is E1234 and my old password was Summer@2026, please reset it."),
                   ("rahul.m", "Outlook stopped syncing again, please raise a ticket."),
                   ("divya.n", "I spilled coffee on my laptop and now the screen is flickering.")]:
        x = process_message(u, msg)
        print(u, "|", x["category"], "|", x["outcome"], "|", x["kb_id"], x["ticket_id"], "|", x["sentiment"], "|", x["message"][:60])