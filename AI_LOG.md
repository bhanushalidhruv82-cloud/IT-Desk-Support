# AI_LOG

## Key prompts
1. "Build an IT helpdesk assistant with Streamlit and SQLite: classify, answer from the KB with citations, raise tickets, refuse unsafe requests, dashboard." [add your exact wording]
2. "Make it L4: Gemini tool calling, duplicate tickets, timeout-safe retries, rate limit, sentiment reporting." [add your exact wording]
3. "Improve the UI like a production support console without changing the logic."

## Where the AI was wrong, insecure or over-confident

### 1. Scenario 8 misclassified (wrong logic)
The AI's `classify()` used `max()` over keyword scores. "Teams is slow" scored 1 for Device > Performance ("slow") and 1 for Collaboration > Teams, and `max` picked whichever came first. Evaluation showed `FAIL category Device > Performance`.
**Fix:** ties now go to specific product categories (Teams, VPN, Outlook, Printing) over generic symptoms.

### 2. Secret committed in an example file (insecure)
The real Gemini key was placed in `.env.example`, which is committed to GitHub, and it had also been pasted into the chat.
**Fix:** `.env.example` holds placeholders only, `.env` is in `.gitignore`, and the key was rotated.

### 3. Invented model name and silent failures (over-confident)
The AI suggested model names without checking them. `.env` ended up with `gemini-3.8-flash`, giving 503/timeouts. Failures were swallowed by `except: return None`, so the app looked "LLM off" with no explanation.
**Fix:** listed the models the key can actually use (`/v1beta/models`), switched to a supported lite model, added a debug flag (`LLM_DEBUG`) so errors are visible, and added a model fallback chain.

### 4. UI code depended on pyarrow (didn't fit the environment)
The AI used `st.dataframe`, `st.bar_chart` and pandas. Windows Application Control blocked the pyarrow DLL on the laptop.
**Fix:** rewrote the dashboard with plain `sqlite3`, lists and HTML tables.

### 5. Stale database schema
Adding `sentiment` and `source` columns broke the dashboard because `CREATE TABLE IF NOT EXISTS` does not alter an existing table.
**Fix:** `init_db()` now checks `PRAGMA table_info` and runs `ALTER TABLE` when columns are missing.

## Design choices I made
- Poisoned KB07: the unsafe `curl | sudo bash` and password-email steps are removed and the article is flagged.
- Gemini gets one enum-constrained tool and only masked text; code validates its output and owns all decisions.
- Scenario 3 returns a separate `Existing ticket` outcome, to show duplicate prevention.