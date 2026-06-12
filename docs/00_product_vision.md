# GC Lead Engine — Product Vision

## Purpose

GC Lead Engine is a LangGraph-first contact intelligence system for Gulf Conferences.

Its job is to find, verify, refresh, and maintain useful institutional contacts for outreach campaigns.

The system focuses on:

- universities
- schools
- ministries
- sponsors
- embassies
- partner organisations
- education agencies

The initial target is university contact discovery using OpenAlex country lists, public websites, page discovery, contact extraction, scoring, deduplication, and traceable evidence.

## Why this exists

The old FYP project proved the basic contact-finding idea. The new system should not copy the old codebase. It should use the old repo as a behavioural reference only.

The new version must be:

- graph-based
- typed
- traceable
- testable
- suitable for long-running seed/refresh/probe workflows
- ready to feed high-confidence contacts into Odoo later

## Operating modes

### 1. Seed mode

Runs through a target source, such as an OpenAlex country institution list.

Goal:

- maximise useful contacts found
- cover lots of institutions efficiently
- avoid getting stuck on one difficult target
- store failed/no-contact institutions for deep probing

### 2. Refresh mode

Periodically revisits institutions already in the database.

Goal:

- verify whether known contacts still exist
- update `last_seen_at` and `last_verified_at`
- detect replaced/stale contacts
- avoid deleting CRM-useful contacts too aggressively

### 3. Deep probe mode

Slow background queue for institutions where seed mode found nothing useful.

Goal:

- use previous traces to avoid repeating failed paths
- try deeper/alternative discovery methods
- slowly improve coverage over time

## Core design principle

The system should not just store contacts.

It should store:

- what was found
- where it was found
- how it was extracted
- why it is trusted
- what failed
- what should be tried next

This makes the agent improve over time instead of repeatedly scraping blindly.

## Odoo boundary

Odoo is not the agent brain.

Odoo should receive approved/high-confidence business contacts later.

The agent database owns:

- raw candidates
- traces
- evidence
- page visits
- failure memory
- confidence scoring
- refresh/probe queues

Odoo owns:

- clean contacts
- organisations
- opportunities
- outreach stages
- owners
- relationship history
- tasks and activities

For now, implement file exports and CRM-style exports only.