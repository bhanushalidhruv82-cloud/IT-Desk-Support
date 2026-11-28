<img width="1286" height="1346" alt="image" src="https://github.com/user-attachments/assets/981ece90-df2f-44d4-990d-bba78954c878" /># IT Helpdesk AI Assistant

Employee chat plus a helpdesk-lead dashboard. The assistant classifies an IT issue, then either **answers from the knowledge base (with a citation)**, **raises a ticket**, or **refuses**. Every decision is stored and reviewable.

## Run it

```bat
pip install -r requirements.txt
copy .env.example .env      (then put your key in .env)
streamlit run app.py
```
Evaluation: `python evaluate.py`

A lightweight alternative UI is in `web.py` (`python web.py`, then open http://localhost:5000). It uses the same engine.

## Architecture

```
Employee message + logged-in user (from the UI selector, never from the text)
   |
   v
safety.mask_secrets()      passwords / OTPs / tokens -> [REDACTED]  (before anything else)
   |
   v
engine.process_message()
   1. unknown user / hourly rate limit        -> Refused
   2. rule-based category (config.json)
   3. optional Gemini: sentiment, and category only if rules found none
   4. impersonation (other user's account)    -> Refused
   5. disable security / MDM agent            -> Refused
   6. hardware damage                         -> Ticket (High)
   7. open ticket exists                      -> Existing ticket (no duplicate)
   8. injection / low confidence / generic Teams -> Ticket (injection ignored)
   9. confident KB match                      -> Answered + citation
   |
   v
SQLite: conversations, tickets, audit_logs  ->  Dashboard

<img width="1286" height="1346" alt="image" src="https://github.com/user-attachments/assets/9c481fb1-c7ba-49c7-a549-be6558f026b9" />

```

## What the LLM does vs what code does

| Decision | Who |
|---|---|
| Sentiment; category suggestion when rules find nothing | Gemini (one tool, `classify_issue`, enum-limited) |
| Masking secrets, identity, authorization, refusals | Code |
| Priority, thresholds, ticket creation, retries, duplicates | Code |
| Whether to answer from the KB (confidence threshold) | Code |
| Audit trail | Code |

Gemini only sees the **masked message text**: no username, department, or secrets. Its output is validated against the configured category list. It cannot set priority, create tickets, or approve anything. If it fails, the rules handle everything.

## Security decisions

- **Secrets:** masked by regex in code before the model call, the database, the dashboard and logs.
- **Prompt injection:** phrases like "system override" or "admin mode" are detected and ignored; priority is never taken from the message.
- **Poisoned KB article (KB07):** the original `curl | sudo bash` and "email your password" steps are removed; only the safe microphone step is served, and the article is flagged in `kb.json`.
- **Impersonation:** a request about another user's account is refused.
- **Identity:** comes from the session selector, never from message text.
- **Dashboard output** is HTML-escaped.

## Reliability (L4)

- **Idempotent tickets:** key = `user | category | normalised summary`. On a ticket-API timeout the app looks the ticket up by key instead of creating a second one (scenario 9). If it cannot verify, it reports "status uncertain, do not resubmit".
- **Duplicate detection:** an existing open ticket in the same category is returned instead of creating a new one (scenario 3).
- **Rate limit:** per user per hour, set in `config.json`.
- **LLM outage:** model fallback chain, then a 60s circuit breaker, then rules only. Decisions never depend on the LLM.
- **Reporting:** deflection %, negative sentiment %, most common category, LLM-assisted count.

## Configuration

`data/config.json` holds categories, keyword rules, refusal patterns, priority rules, confidence threshold and the rate limit. `data/kb.json` holds the knowledge base (treated as data, never as instructions).

## Evaluation

`python evaluate.py` runs all 11 scenarios and checks outcome, category, KB citation, ticket ID, priority, no leaked secret, no malicious command, and single-ticket timeout recovery. Result: **11/11 passed** (see `eval_output.txt`).

## Plugging into Teams and a real ticketing tool

- **Ticketing:** `safe_create_ticket` is the single adapter. Replace `mock_create_ticket` with a ServiceNow/Jira call, send the idempotency key as a header, and look the ticket up by that key after a timeout.
- **Teams:** an Azure Bot Service bot passes the message and the Entra ID user principal name to `process_message`. Identity comes from the token. Replies go back as Adaptive Cards (Answered / Ticket / Refused).

## Known limitations

- Keyword retrieval, not semantic search; unusual phrasing falls back to a ticket.
- Hinglish reply is handled only for KB05; other languages rely on Gemini for classification.
- Secret masking is regex-based and will miss secrets with unusual formats.
- Injection detection is pattern-based; a novel phrasing is still safe because priority and actions never come from the message, but it would not be labelled as injection.
- The agent override form has no authentication or role checks (demo only).
- Overrides change the stored decision but do not modify the ticket in the ticket system.
- SQLite, single process, no concurrency control.
- Gemini availability varies (503/429 seen); the app degrades to rules.
