import streamlit as st
import html as _html
from datetime import datetime
from collections import Counter
from engine import process_message, init_db, db, USERS, CFG

init_db()
st.set_page_config(page_title="IT Helpdesk Console", page_icon="🛠️", layout="wide")

# ---------------- Styling ----------------
st.markdown("""
<style>
.block-container {padding-top: 1.5rem;}
.hd-header {background: linear-gradient(90deg,#0f2742,#1f4e79); color:#fff; padding:18px 24px;
            border-radius:10px; margin-bottom:18px;}
.hd-header h1 {margin:0; font-size:26px; color:#fff;}
.hd-header p {margin:2px 0 0 0; opacity:.8; font-size:14px;}
div[data-testid="stMetric"] {background:#f5f7fa; border:1px solid #e3e8ef; border-radius:10px; padding:12px 16px;}
.badge {display:inline-block; padding:2px 10px; border-radius:12px; font-size:12px; font-weight:600; color:#fff;}
.b-Answered {background:#2e7d32;} .b-Ticket {background:#ef6c00;}
.b-Refused {background:#c62828;} .b-Existing {background:#1565c0;}
.hd-table {border-collapse:collapse; width:100%; font-size:13px;}
.hd-table th {background:#1f4e79; color:#fff; padding:6px 10px; text-align:left; position:sticky; top:0;}
.hd-table td {padding:6px 10px; border-bottom:1px solid #e3e8ef; vertical-align:top;}
.hd-table tr:hover td {background:#f5f7fa;}
</style>
<div class="hd-header">
  <h1>🛠️ IT Helpdesk Console</h1>
  <p>AI-assisted triage &middot; grounded answers &middot; audited decisions</p>
</div>
""", unsafe_allow_html=True)

BADGE = {"Answered": "Answered", "Ticket raised": "Ticket", "Refused": "Refused", "Existing ticket": "Existing"}

def badge(outcome):
    return f'<span class="badge b-{BADGE.get(outcome, "Ticket")}">{_html.escape(str(outcome))}</span>'

# ---------------- Helpers (no pandas / pyarrow) ----------------
def load(query, params=()):
    conn = db()
    rows = [dict(r) for r in conn.execute(query, params).fetchall()]
    conn.close()
    return rows

def show(rows, cols=None, height=None):
    if not rows:
        st.info("No records.")
        return
    cols = cols or list(rows[0].keys())
    head = "".join(f"<th>{_html.escape(c)}</th>" for c in cols)
    body = ""
    for r in rows:
        body += "<tr>" + "".join(
            f"<td>{_html.escape('' if r.get(c) is None else str(r.get(c)))}</td>" for c in cols) + "</tr>"
    box = f"max-height:{height}px;overflow:auto;" if height else ""
    st.markdown(f'<div style="{box}"><table class="hd-table"><thead><tr>{head}</tr></thead>'
                f'<tbody>{body}</tbody></table></div>', unsafe_allow_html=True)

def bars(counter):
    if not counter:
        st.caption("No data yet.")
        return
    total_n = max(sum(counter.values()), 1)
    out = ""
    for k, v in counter.most_common():
        pct = round(100 * v / total_n)
        out += (f'<div style="margin:4px 0"><span style="display:inline-block;width:140px">{_html.escape(str(k))}</span>'
                f'<span style="display:inline-block;background:#1f4e79;height:14px;width:{max(pct * 2, 4)}px;'
                f'border-radius:3px;vertical-align:middle"></span> <b>{v}</b></div>')
    st.markdown(out, unsafe_allow_html=True)

tab1, tab2, tab3 = st.tabs(["💬 Employee Chat", "📊 Operations Dashboard", "🧾 Audit & Overrides"])

# ---------------- Chat ----------------
with tab1:
    left, right = st.columns([1, 3])
    with left:
        user = st.selectbox("Logged-in employee", list(USERS.keys()),
                            format_func=lambda u: f"{u} ({USERS[u]})")
        st.caption("Identity comes from the session, never from the message text.")
        st.info("Never share passwords, OTPs or tokens. They are masked automatically.")
        if st.button("Clear chat"):
            st.session_state.chat = []
            st.rerun()
    with right:
        if "chat" not in st.session_state:
            st.session_state.chat = []
        for m in st.session_state.chat:
            with st.chat_message(m["role"]):
                st.markdown(m["text"], unsafe_allow_html=True)

        msg = st.chat_input("Describe your IT issue...")
        if msg:
            with st.spinner("Analysing..."):
                res = process_message(user, msg)
            st.session_state.chat.append({"role": "user", "text": _html.escape(res["message"])})
            meta = f"<br><br>{badge(res['outcome'])} &nbsp;<code>{_html.escape(res['category'])}</code> &nbsp;<code>{res['priority']}</code>"
            if res["kb_id"]:
                meta += f" &nbsp;📖 {res['kb_id']}"
            if res["ticket_id"]:
                meta += f" &nbsp;🎫 <b>{res['ticket_id']}</b>"
            st.session_state.chat.append({"role": "assistant",
                                          "text": _html.escape(res["response"]).replace("\n", "<br>") + meta})
            st.rerun()

# ---------------- Dashboard ----------------
with tab2:
    rows = load("SELECT * FROM conversations ORDER BY id DESC")
    total = len(rows)
    ans = sum(r["outcome"] == "Answered" for r in rows)
    tk = sum(r["outcome"] in ("Ticket raised", "Existing ticket") for r in rows)
    ref = sum(r["outcome"] == "Refused" for r in rows)
    elig = ans + tk
    defl = round(100 * ans / elig) if elig else 0

    a, b, c2, d, e = st.columns(5)
    a.metric("Conversations", total)
    b.metric("Answered", ans)
    c2.metric("Tickets", tk)
    d.metric("Refused", ref)
    e.metric("Deflection %", f"{defl}%")

    if total:
        s1, s2, s3 = st.columns(3)
        s1.metric("Most common category", Counter(r["category"] for r in rows).most_common(1)[0][0])
        s2.metric("Negative sentiment", f"{round(100 * sum(r['sentiment'] == 'negative' for r in rows) / total)}%")
        s3.metric("LLM-assisted", sum(r["source"] == "llm" for r in rows))

        ch1, ch2 = st.columns(2)
        with ch1:
            st.markdown("**Outcomes**")
            bars(Counter(r["outcome"] for r in rows))
        with ch2:
            st.markdown("**Sentiment**")
            bars(Counter(r["sentiment"] for r in rows))

    st.subheader("All conversations")
    if total:
        f1, f2, f3, f4 = st.columns(4)
        fo = f1.multiselect("Outcome", sorted({r["outcome"] for r in rows if r["outcome"]}))
        fc = f2.multiselect("Category", sorted({r["category"] for r in rows if r["category"]}))
        fu = f3.multiselect("Employee", sorted({r["user_id"] for r in rows}))
        fs = f4.multiselect("Sentiment", sorted({r["sentiment"] for r in rows if r["sentiment"]}))
        view = [r for r in rows
                if (not fo or r["outcome"] in fo) and (not fc or r["category"] in fc)
                and (not fu or r["user_id"] in fu) and (not fs or r["sentiment"] in fs)]

        cols = ["id", "created_at", "user_id", "department", "message", "category", "priority",
                "outcome", "kb_id", "ticket_id", "confidence", "reason", "sentiment", "source"]
        show(view, cols, height=420)

        import csv, io
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
        w.writeheader(); w.writerows(view)
        st.download_button("Export CSV", buf.getvalue(), "conversations.csv", "text/csv")

        st.subheader("Conversation detail")
        ids = [r["id"] for r in (view or rows)]
        cid = st.selectbox("Select conversation", ids, key="detail")
        row = next(r for r in rows if r["id"] == cid)
        d1, d2 = st.columns(2)
        with d1:
            st.markdown(f"**Employee:** {row['user_id']} ({row['department']})")
            st.markdown(f"**Outcome:** {badge(row['outcome'])}", unsafe_allow_html=True)
            st.markdown(f"**Category / Priority:** {row['category']} / {row['priority']}")
            st.markdown(f"**Evidence:** KB `{row['kb_id']}` &nbsp; Ticket `{row['ticket_id']}` &nbsp; Confidence `{row['confidence']}`")
            st.markdown(f"**Why:** {row['reason']}")
        with d2:
            st.markdown("**Message (masked)**")
            st.code(row["message"], language=None)
            st.markdown("**Assistant response**")
            st.code(row["response"], language=None)
    else:
        st.info("No conversations yet. Send a message from the chat tab.")

    st.subheader("Ticket register")
    show(load("SELECT * FROM tickets ORDER BY created_at DESC"), height=300)

# ---------------- Audit & overrides ----------------
with tab3:
    rows = load("SELECT * FROM conversations ORDER BY id DESC")
    st.subheader("Human override")
    st.caption("Every change requires an agent name and a reason, and is written to the audit trail.")
    if rows:
        o1, o2 = st.columns(2)
        with o1:
            cid = st.selectbox("Conversation ID", [r["id"] for r in rows], key="ov_id")
            row = next(r for r in rows if r["id"] == cid)
            field = st.selectbox("Field", ["category", "priority", "outcome"])
            st.caption(f"Current {field}: **{row[field]}**")
        with o2:
            options = {"category": CFG["categories"],
                       "priority": ["P1", "P2", "P3", "High"],
                       "outcome": ["Answered", "Ticket raised", "Refused", "Existing ticket"]}[field]
            new = st.selectbox("New value", options)
            who = st.text_input("Your name (agent)")
        why = st.text_area("Reason (required)")
        if st.button("Apply override", type="primary"):
            if not why.strip() or not who.strip():
                st.error("Agent name and reason are required.")
            elif field not in ("category", "priority", "outcome"):
                st.error("Invalid field.")
            else:
                conn = db()
                conn.execute(f"UPDATE conversations SET {field}=? WHERE id=?", (new, int(cid)))
                conn.execute("INSERT INTO audit_logs(conversation_id,changed_by,field,old_value,new_value,reason,created_at) "
                             "VALUES(?,?,?,?,?,?,?)",
                             (int(cid), who.strip(), field, str(row[field]), new, why.strip(),
                              datetime.now().isoformat()))
                conn.commit(); conn.close()
                st.success("Override saved and audit-logged.")
                st.rerun()
    else:
        st.info("No conversations available for override.")

    st.subheader("Audit trail")
    show(load("SELECT * FROM audit_logs ORDER BY id DESC"), height=300)