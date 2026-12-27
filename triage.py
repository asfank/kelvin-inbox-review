"""Deterministic, draft-only inbox triage for the supplied Kelvin sample.

No model, network, mail sending, or ticket writes. All dates are evaluated
against message receipt time (historical replay), not the computer clock.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import date, datetime, timedelta
import json
from pathlib import Path
import re
from typing import Any

ROOT = Path(__file__).resolve().parent
REF = re.compile(r"(?<![A-Z0-9])SR[\s-]*(\d+)(?![A-Z0-9])", re.I)
SENSITIVE_NUMBER = re.compile(r"(?<!\d)(?:\d{4}[ -]?\d{4}[ -]?\d{4}|(?:\+91[ -]?)?\d{5}[ -]?\d{5})(?!\d)")
STATUS_INTENT = re.compile(r"\b(status|scheduled|date|confirmed|update|when|kab|where)\b", re.I)
HINDI = re.compile(r"\b(kab|bhaiya|mera|batao|hoga|aayega)\b", re.I)
MAX_SNAPSHOT_AGE = timedelta(hours=24)  # pilot assumption, not an SLA


def redact(text: str) -> str:
    # Deliberately narrow: covers the sample's Aadhaar and phone formats only.
    return SENSITIVE_NUMBER.sub("[redacted number]", text)


def parse_time(value: str) -> datetime:
    moment = datetime.fromisoformat(value)
    if moment.tzinfo is None:
        raise ValueError("Timestamps require a timezone offset")
    return moment


def refs(text: str) -> tuple[list[str], bool]:
    matches = REF.findall(text)
    return list(dict.fromkeys(f"SR-{digits}" for digits in matches if len(digits) == 5)), any(len(d) != 5 for d in matches)


def ticket_facts(ticket: dict | None, exported_at: str) -> dict | None:
    if not ticket:
        return None
    return {**{key: ticket.get(key) for key in ("ticket", "status", "visit_date", "slot")}, "exported_at": exported_at}


def schedule_phrase(ticket: dict) -> str:
    day = date.fromisoformat(ticket["visit_date"]).strftime("%d %B %Y").lstrip("0")
    slot = ticket["slot"].replace("-", "–")
    return f"{day}, {slot} (India time)"


def triage(data: dict[str, Any]) -> dict[str, Any]:
    export = data["open_tickets_export"]
    exported_at = export["exported_at"]
    snapshot_time = parse_time(exported_at)
    tickets = {}
    for ticket in export["tickets"]:
        key = ticket["ticket"].upper()
        if key in tickets:
            raise ValueError(f"Duplicate ticket in export: {key}")
        tickets[key] = ticket
    messages = data["inbox"]
    if len({m["id"] for m in messages}) != len(messages):
        raise ValueError("Duplicate email IDs")
    ordered = sorted(messages, key=lambda m: parse_time(m["received"]))
    seen: dict[str, list[str]] = {}
    rows = []
    for message in ordered:
        received = parse_time(message["received"])
        raw = message["subject"] + "\n" + message["body"]
        query = raw.casefold()
        ids, malformed = refs(raw)
        ref = ids[0] if len(ids) == 1 and not malformed else None
        ticket = tickets.get(ref)
        earlier = list(seen.get(ref, [])) if ref else []
        if ref:
            seen.setdefault(ref, []).append(message["id"])
        hinglish = bool(HINDI.search(raw))
        result = {
            "message_id": message["id"], "received": message["received"],
            "subject": redact(message["subject"]), "ticket_ref": ref,
            "related_message_ids": earlier, "evidence": ticket_facts(ticket, exported_at),
            "language": "Hinglish" if hinglish else "English",
        }

        def decision(intent: str, route: str, priority: str, reason: str,
                     action: str, draft: str | None = None) -> None:
            result.update(intent=intent, route=route, priority=priority, reason=reason,
                          next_action=action, draft=draft)

        # Higher-risk language always wins over a seemingly routine ticket query.
        if re.search(r"\b(burning|smoke|sparks?|electric shock|fire|overheat(?:ing)?)\b", query):
            decision("Product safety", "escalate", "urgent", "Possible electrical/product hazard; do not give troubleshooting instructions.",
                     "Alert the product-safety lead immediately; verify contact and arrange qualified assessment.",
                     "I'm sorry this happened. Please keep the appliance unplugged and do not use it until it has been assessed by a qualified technician. If there is immediate danger, contact emergency services. Our product-safety team needs to review your report.")
        elif re.search(r"\b(aadhaar|aadhar|passport|identity document)\b", query) or (SENSITIVE_NUMBER.search(raw) and "warranty" in query):
            decision("Sensitive documents", "escalate", "high", "Message contains or mentions sensitive identity material; attachments are unavailable.",
                     "Restrict access; verify whether the document is needed and use an approved secure channel. Do not echo it or forward it to a model.")
        elif re.search(r"\b(consumer forum|legal action|third visit|leaking again)\b", query):
            decision("Repeat service complaint", "escalate", "high", "Repeat repair failure and/or formal complaint; export cannot resolve it.",
                     "Assign to a service lead; check repair history and reopen or arrange follow-up only after verification.",
                     "I'm sorry the problem has returned despite earlier visits. Your report needs review by our service team. We need to check the previous repairs before confirming the next step.")
        elif re.search(r"\b(rude|extra in cash|misconduct|harass(?:ment|ed)?)\b", query):
            decision("Technician conduct", "escalate", "high", "Allegation of misconduct or an unauthorized charge; a closed ticket does not settle it.",
                     "Escalate to the service supervisor; verify the requested charge and investigate the report.",
                     "I'm sorry to hear about your experience. We need to investigate the technician's conduct and the reported charge before confirming our findings. Thank you for bringing this to our attention.")
        elif len(earlier) >= 2 or re.search(r"\b(third mail|very disappointed)\b", query):
            decision("Repeated follow-up", "escalate", "high", "Multiple same-ticket messages or explicit frustration; no live technician location is available.",
                     "Review related messages, verify that they belong to the same customer, and contact dispatch before replying.",
                     "I'm sorry you've had to follow up again. The service team needs to check the current visit status with dispatch before we can confirm an arrival time.")
        elif re.search(r"\b(invoice|payment reminder)\b", query) and re.search(r"\b(overdue|accounts|compressor spares)\b", query):
            decision("Supplier invoice", "internal", "normal", "Supplier payment request, not customer service.", "Route to finance; verify invoice independently. Do not authorize payment or send a customer reply.")
        elif "partnership" in query or "show you how" in query:
            decision("Sales outreach", "internal", "low", "Unsolicited business outreach rather than a support request.", "Route to the relevant business inbox or close under the team's policy; no customer reply drafted.")
        elif re.search(r"\b(refund|money back)\b", query):
            decision("Refund", "manual", "normal", "No order, returns or payment data supplied.", "Verify the order and refund status in the commerce/payment system before making commitments.",
                     "I'm sorry you're still waiting for your refund. We need to check your return and payment records before confirming the status or a refund date.")
        elif re.search(r"\bcancel\b", query):
            decision("Cancellation", "manual", "normal", "A cancellation changes service state; this tool cannot change or verify it.", "Verify customer identity, cancel in the field-service system if authorized, and confirm the actual result.",
                     "We've received your request to cancel the service visit. We need to verify the request before confirming whether it has been cancelled.")
        elif re.search(r"\binstallation\b", query):
            decision("New installation", "manual", "normal", "Installation booking and policy data were not supplied.", "Check product eligibility and the official installation booking process; provide verified instructions.")
        elif not STATUS_INTENT.search(raw):
            decision("Unclassified", "manual", "normal", "No supported routine intent matched.", "Read the original message and decide the correct queue.")
        elif malformed or len(ids) != 1:
            decision("Ticket clarification", "manual", "normal", "Missing, malformed or ambiguous ticket reference; no fuzzy lookup.", "Ask for the full service request number; verify identity before sharing details.",
                     "Could you please confirm your complete service request number, starting with SR-? We need it to check the right request.")
        elif ticket is None:
            decision("Ticket not found", "manual", "normal", "Exact reference is absent from this export; it may exist elsewhere.", "Search the live system and verify identity; do not claim the ticket does not exist.",
                     "We couldn't verify the request in the available service records. Could you please confirm the full service request number so our team can check it?")
        elif not timedelta(0) <= received - snapshot_time <= MAX_SNAPSHOT_AGE:
            decision("Stale or future snapshot", "manual", "normal", "Snapshot is too old or later than this message for a reliable historical draft.", "Refresh the service record before replying.")
        elif ticket["status"] == "scheduled" and ticket.get("visit_date") and ticket.get("slot"):
            visit_day = date.fromisoformat(ticket["visit_date"])
            if visit_day <= received.date():
                decision("Same-day or overdue visit", "manual", "high" if earlier or visit_day < received.date() else "normal", "A scheduled slot is not a live ETA; check dispatch for same-day or past visits.",
                         "Verify identity and check dispatch for actual technician status before replying.",
                         f"I'm sorry for the wait. Our last service record lists {ref} for {schedule_phrase(ticket)}. We need to check dispatch before confirming when the technician will arrive.")
            else:
                phrase = schedule_phrase(ticket)
                draft = (f"Namaste! {ref} ke liye hamare service record mein visit {phrase} ke liye scheduled hai. Yeh technician ki live arrival confirmation nahi hai." if hinglish else
                         f"Hello! Our last service record shows {ref} scheduled for {phrase}. This is the recorded appointment window, not a live technician arrival confirmation.")
                decision("Scheduled service status", "draft_review", "normal", "Exact ticket match and a dated future slot in the export.", "Verify recipient identity and refresh the ticket; check related messages before approving the draft.", draft)
        elif ticket["status"] == "unassigned":
            draft = (f"Namaste! {ref} abhi unassigned hai. Technician ki visit date abhi confirm nahi hui hai." if hinglish else
                     f"Hello! Our last service record shows {ref} is awaiting technician assignment. No visit date is confirmed in that record.")
            decision("Awaiting assignment", "draft_review", "normal", "Exact ticket match; no technician assignment or appointment in the export.", "Verify identity and refresh the ticket; check assignment queue before sending.", draft)
        elif ticket["status"] == "awaiting_part":
            decision("Awaiting part", "draft_review", "normal", "Exact ticket match; status is awaiting part and there is no date.", "Verify identity and refresh the record; do not invent a parts ETA.",
                     f"Hello! The last service record for {ref} shows that it is awaiting a part. The record does not include a confirmed visit date.")
        else:
            decision("Other ticket status", "manual", "normal", "Ticket state lacks a supported, reliable reply template.", "Verify identity and inspect the live record before replying.")
        rows.append(result)
    return {
        "mode": "historical_replay_draft_only", "snapshot_at": exported_at,
        "policy": {"max_snapshot_age_hours": 24, "auto_send": False, "identity_verified": False},
        "summary": {"messages": len(rows), "routes": dict(Counter(r["route"] for r in rows)),
                    "priorities": dict(Counter(r["priority"] for r in rows)), "drafts": sum(r["draft"] is not None for r in rows)},
        "messages": rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=ROOT / "data/client-inbox.json")
    parser.add_argument("--out", type=Path, default=ROOT / "outputs")
    args = parser.parse_args()
    report = triage(json.loads(args.input.read_text(encoding="utf-8")))
    args.out.mkdir(parents=True, exist_ok=True)
    json_path = args.out / "review.json"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    # Avoid closing the inert script element even if an input contains markup.
    embedded = json.dumps(report, ensure_ascii=True).replace("<", "\\u003c")
    html = (ROOT / "review_template.html").read_text(encoding="utf-8").replace("__REPORT_JSON__", embedded)
    (args.out / "review.html").write_text(html, encoding="utf-8")
    print(json.dumps(report["summary"], indent=2))
    print(f"Wrote {json_path} and {args.out / 'review.html'} (no mail sent)")


if __name__ == "__main__":
    main()
