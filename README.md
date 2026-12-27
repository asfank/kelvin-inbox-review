# Kelvin support inbox review

A small, offline first cut for Kelvin Home Appliances. It turns a day's inbox and a service-ticket export into a **draft-only review queue**, rather than sending customer replies or changing tickets. The provided data is fictional.

## Run it

Requires Python 3.10+; no dependencies, accounts, network access, model API or keys.

```sh
python triage.py
```

Open `outputs/review.html` in a browser for the review desk, or inspect `outputs/review.json` for the complete machine-readable output. These files are included so you can inspect the sample run without executing anything. The command regenerates both.

To run on another file with the same schema:

```sh
python triage.py --input path/to/inbox.json --out outputs
```

Tests (standard library `unittest`):

```sh
python -m unittest discover -s tests -v
```

See [the client note](CLIENT_NOTE.md) for the rollout recommendation.

## What the sample run produced

| Route | Messages | What happens next |
|---|---:|---|
| Routine draft review | 9 | Check identity and live ticket; edit and approve manually |
| Manual handling | 8 | Investigate or clarify; draft acknowledgements provided where appropriate |
| Escalation | 5 | Prioritize safety, sensitive documents, repeat complaint or misconduct |
| Internal routing | 2 | Finance or sales queue; no customer reply |
| **Total** | **24** | **Nothing automatically sent** |

20 of 24 messages have suggested text, but only 9 are routine service-status draft candidates. A draft is not a permission to send. All 24 receive a route, reason, priority and concrete next action. The output contains relevant ticket facts, the snapshot timestamp and prior same-ticket message IDs when available.

| Message | Decision |
|---|---|
| m01 | Same-day visit: check dispatch, no live ETA |
| m02 | Refund: check missing order/payment records |
| m03 | Repeat failure/formal complaint: escalate |
| m04 | Unassigned technician: Hinglish draft, no date invented |
| m05 | Scheduled service: recorded date and slot |
| m06 | Supplier invoice: finance |
| m07 | Same-day follow-up: check dispatch, link m01 |
| m08 | Sensitive identity material: restrict access, no draft |
| m09 | Scheduled service: recorded date and slot |
| m10 | Awaiting part: no unsupported ETA |
| m11 | Possible electrical hazard: urgent escalation |
| m12 | Scheduled service: recorded date and slot |
| m13 | Cancellation: verify and execute manually; no false confirmation |
| m14 | Incomplete ticket ID: request clarification, no fuzzy match |
| m15 | Third follow-up: escalate, link m01 and m07 |
| m16 | Sales outreach: internal routing |
| m17 | Scheduled service: recorded date and slot |
| m18 | Refund: check missing order/payment records |
| m19 | Scheduled service: recorded date and slot |
| m20 | Technician misconduct/charge allegation: escalate |
| m21 | Ticket absent from export: live lookup/clarification |
| m22 | Scheduled service: recorded date/slot, link m12 |
| m23 | New installation: verify official booking policy |
| m24 | Scheduled service: normalize `sr 40133`, Hinglish draft |

## How it works

```text
Inbox + ticket snapshot
    -> validate and index exact ticket references
    -> process chronologically, track prior messages by ticket
    -> safety/privacy/complaint rules first
    -> route non-support or unsupported actions
    -> draft ticket-grounded routine statuses if supported
    -> JSON audit rows + offline HTML review desk
```

- **Exact retrieval:** case/space/hyphen differences are normalized, but only complete five-digit ticket IDs are matched. Missing or ambiguous references never get a guessed lookup.
- **A historical replay:** The export was taken at 07:00 on 11 December 2026. The 24-hour maximum age is a conservative pilot assumption, applied against the timestamp of each message, not today's date. Same-day or past scheduled visits need dispatch verification. A schedule is not a live ETA. In production, a fresh record and ownership/recipient check must be required before sending. This dataset has no reliable sender identity.
- **Scope:** Explicit risk and state-change requests take precedence over status templates. Unknown cases fall back to manual. No refunds, cancel actions, attachment processing, payments or technician booking are performed. The export's heading says open tickets, but closed records exist; their presence is not proof an issue is resolved.
- **Privacy:** No external model calls. Generated reports do not copy email bodies. The subject is scrubbed for the sample's identity/phone number formats. This is **not** comprehensive PII detection; production must minimize data by design and use proper access controls. The original synthetic input is preserved for reproducibility.
- **Language:** A few common Hinglish markers select simple Romanized Hindi drafts for relevant status messages. This is not general multilingual understanding.

I chose a transparent rules-and-templates baseline: the sample is small, simple ticket lookups are deterministic, and a model would not create missing live data or authorization. The trade-off is weaker coverage of novel wording, typos, mixed intents and other languages. No inference API is used, and there is no hidden prompt or API key.

## Review desk

Open `outputs/review.html` directly (no web server required). Urgent and high-priority messages appear first; filter by route/priority, inspect evidence/reason, edit a draft, select a disposition, and leave a note. **Export reviewed queue** downloads a JSON file containing the review decisions. It does not update the source system. Edits are session-only until exported, and there is no sign-in or durable multi-agent review history. Operators must consult underlying emails in the actual inbox; attachments are not included in this dataset.

For a production pilot, show reviewer identity, before/after drafts, corrections and outcome on the ticket; collect accepted vs. rejected draft reasons and use them to improve the baseline. Track false-low-risk decisions, unsupported claims, time per review and customer recontacts. Keep an always-available human fallback and an explicit stop switch.

## Volume and rough cost

1,800 messages/week is about 7,800/month (52 weeks / 12). This deterministic path needs no model inference: **$0 in model fees**, not $0 total cost. It can run on an existing support workstation during the pilot. A basic worker/storage sandbox might be budgeted at roughly $10–$30/month as a planning allowance, excluding email/ticket-system integration, logging, monitoring and staff time; this is not a vendor quote. The expensive parts will be integrations and human review, not this computation.

The sample's 9/24 routine candidates suggest roughly 675/week *if* representative; saving one minute per such review would mean ~11 hours/week. That's an unvalidated scenario, not a measured saving. Start with a larger stratified labeled sample and a few days in shadow mode before forecasting savings or expanding automation.

## Verification and what I'd change

Six regression tests cover the reviewed sample route for every message, safety/privacy overrides, exact/ambiguous references, the output dates, follow-up links, stale snapshots, no state changes and safe HTML embedding. Generated output is deterministic. Tests assess this small sample and a few perturbations, not broad real-world accuracy. The generated HTML data and JavaScript syntax were checked; interactive browser smoke testing was blocked by the missing local browser binary. Use the review desk steps above for a manual check.

With more time, I'd integrate a read-only authenticated ticket lookup and sender-to-ticket ownership check, then collect human-labeled messages to evaluate false negatives before adding a constrained model for broader language understanding. Those are prerequisites to even narrowly scoped automatic replies. A production mail connector, review persistence, model, load benchmark and actual live deployment are intentionally out of scope.

## Files

- `triage.py` — standard-library pipeline and command-line entry point
- `review_template.html` — offline review interface template
- `data/client-inbox.json` — supplied invented inbox and ticket snapshot
- `outputs/review.json` — complete run, all 24 messages
- `outputs/review.html` — standalone generated review interface
- `tests/test_triage.py` — automated tests
- `CLIENT_NOTE.md` — client-facing note

Public demo copy: synthetic personal-number strings in the sample input have been redacted. The generated review and test expectations are unchanged.

## Public demo

[Open the interactive review queue](https://kelvin-inbox-review-demo.plaidlark512.chatgpt.site). The hosted dashboard displays the complete historical replay; its filters, evidence panel, draft editing and review disposition were checked in a browser.
