---
name: protect-email
description: >-
  MUST run before any outbound email job sending more than 50 emails total, and
  before any automated or cold outreach (campaigns, sequences, warmup, bulk
  sends, mail merges) of any size; also when a sending domain shows bounces,
  spam placement or block notices. Gates launch and enrolls mailboxes in daily
  warmup and monitoring.
---
# Outbound email domain protection

Self-run replacement for a paid cold-email tool's domain protection (warmup, caps, rotation, verification, placement tests, auto-pause). No campaign or automated send may go out unless every step below passes.

**When to invoke (mandatory):** any outbound email job that will send more than 50 emails in total (one campaign, sequence, batch, mail merge or loop, counted across all mailboxes and days), and any automated or cold outreach of any size. Run this skill before the first send; if it was skipped, stop sending and run it. Fail closed: if a check can't run, treat it as failed.

## Hard rules
- The primary brand domain never sends cold or automated outreach, never joins warmup, and never appears in cold copy (no URL, no plain-text mention). Cold mail goes only from dedicated secondary (lookalike) domains.
- Every outgoing message to a prospect still follows the assistant's normal send rules (user approval for the campaign, list and copy).
- No open-tracking pixels, no click-tracking or shared tracking domains, no attachments, no links in the first email. Plain text. Measure by replies.
- Every email carries a one-line opt-out and a postal address; honor opt-outs instantly via a global suppression list.
- Send through official APIs only (Gmail API with service-account delegation; Microsoft Graph with an Entra app scoped by an application access policy). No basic-auth SMTP, no scripted webmail logins.
- Match providers: Office 365 / Outlook targets (MX ends in mail.protection.outlook.com) go from Microsoft 365 mailboxes; Google targets from Google mailboxes.
- Never use a trial tenant for sending; keep a tenant under 31 days old on warmup only.

## Pre-launch gate (all must pass)
1. Sender domain is not the brand domain; copy lint finds no brand domain, links, pixels or attachments.
2. DNS (DNS-over-HTTPS or a real resolver): MX present; SPF includes only the real sender and ends ~all or -all; DKIM selector resolves; DMARC p=quarantine or p=reject with alignment and a monitored rua mailbox.
3. Test send to a Microsoft 365 seed shows spf=pass, dkim=pass, dmarc=pass in Authentication-Results.
4. Domain and any link domain not listed on Spamhaus DBL, SURBL, URIBL (needs a working resolver or Spamhaus DQS key; otherwise check manually and record it).
5. Mailbox has at least 14 days of self-run warmup with no policy-block bounces.
6. Seed placement: at least 80% inbox on the last 10 seed sends across Outlook.com and Microsoft 365, SCL under 5, no SFV:SPM.
7. List verified with a paid verifier; invalid removed; catch-alls tagged, capped at about 10% of a mailbox's daily sends and sent last.
8. Suppression list loaded; reply-stops-sequence and opt-out handling tested end to end.
9. Daily caps set per the ramp below; mailboxes enrolled in the daily warmup and monitoring routine.
10. Human sign-off on copy and list source.

## Ramp (per mailbox)
| Days | Warmup/day | Campaign/day |
|---|---|---|
| 1-3 | 2-3 | 0 |
| 4-7 | 4-6 | 0 |
| 8-14 | 6-10 | 0 |
| 15-21 | 8-12 | Google 5, Outlook 3 |
| 22-35 | 10-15 | Google +2 every 2 days to 15-20; Outlook to 5 |
| 36+ | 10-15 | Google max 15-20; Outlook max 5-7 |
Advance only while all daily signals are green; hold if seed inbox rate is near 80%; step back one level on any warning. Keep warmup running (weekdays ~90%) for as long as the mailbox sends.

## Warmup mechanics
- Owned mailboxes (8+ across at least 3 secondary domains and 2 providers) exchange 2-4 message LLM-written threads: varied topics, personas, length 15-120 words, greetings and signatures; no shared tags or tokens; track threads by Message-ID in the database.
- Business-hours sends with random 4-25 minute gaps; reply delay median ~90 min (20 min-6 h); ~5% weekend activity; no pair more than ~1 thread/day; 8+ partners per mailbox per week.
- Receivers: mark read 85-95%, reply 25-40%, star/flag 5-10%, important 10-15%; move a share of spam-foldered warmup mail to inbox / mark not junk, and log every spam hit as a metric.
- Add a few real personal inboxes (Gmail, Outlook, iCloud, Yahoo) that occasionally reply for real.
- Measurement seeds are separate: never warmed, never rescued, no allow rules.

## Daily monitoring and auto-pause
Run every 5 minutes for bounces/replies and daily for the rest. If monitoring hasn't run in 24 h, pause all sending.
| Signal | Threshold | Action |
|---|---|---|
| Policy-block bounce (5.7.1, 5.7.511, 5.7.515, 5.7.606-649, 5.7.703/705/708/750, Gmail unsolicited or 4.7.x rate limits) | any | pause mailbox; 2+ mailboxes on a domain in 24 h pauses the domain; human must resume |
| Hard bounces (5.1.1, 5.1.10) | 2 of last 30, or >2% of last 50 | pause mailbox 48 h, re-verify list |
| Domain bounces | >2% of last 200 | pause domain |
| Complaint-style replies | 2 in 7 days per mailbox, or 0.3% of 300+ per domain | pause mailbox, then domain |
| Seed placement | <80% inbox on last 10 | halve caps |
| Seed placement | <60%, two tests in a row in Junk, SCL 9 or SFV:SPM | pause |
| Warmup spam-folder rate | >10% over 3 days / >30% | halve volume / pause campaigns |
| Reply rate (150+ sends) | <1% or down 75% vs 14-day average | investigate, halve caps |
| Mailbox error (auth, suspended, send limit, repeated 4xx) | any | pause, alert |
| DNS drift or blacklist hit | any | pause domain |
Every pause alerts the owner in plain language: which mailbox or domain, why, and what to do.

## Weekly
- Seed placement test per mailbox with real copy; review DMARC aggregate reports; blacklist sweep.
- No mailbox over 20% of traffic; trend report of sends, replies, bounces and suppressions to the owner.
- Check seed and API credentials still work; review Microsoft tenant outbound reports and Defender Restricted entities (manual); rotate personas and topics.

## Provider limits (ceilings, stay far below)
- Google Workspace: 2,000 messages/day, lower for new or trial accounts.
- Microsoft 365: 10,000 recipients/day per mailbox, 30 messages/minute; tenant external cap 500 x licenses^0.7 + 9,500, at 10% for the first 31 days and 25% for days 31-60.
