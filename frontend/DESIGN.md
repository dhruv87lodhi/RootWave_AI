# RootWave — Frontend Design Rules

This document defines the visual and engineering standards for RootWave.

## 1. Visual Direction
- **Marketing Landing (`/`)**: Dark navy and electric-blue aesthetic (`#0B1224`, `#111B33`, `#416DFF`) inspired by technical SaaS observability landing pages.
- **Internal Application**: Light workspace theme with a persistent dark navy sidebar:
  - Sidebar: `#111B33` (`--rw-sidebar`)
  - Main background: `#F4F6FA` (`--rw-bg`)
  - Cards: `#FFFFFF` (`--rw-surface`)
  - Headings / primary text: `#17243B` (`--rw-ink`)
  - Secondary text: `#64748B` (`--rw-muted`)
  - Borders: `#E5EAF2` (`--rw-border`)
  - Primary blue: `#416DFF` (`--rw-accent`)
  - Teal success: `#168A70` (`--rw-success`)
  - Amber warning: `#D99A36` (`--rw-warning`)
  - Red critical/error: `#D94B4B` (`--rw-danger`)
- **Typography**: Inter / system sans-serif UI (`--rw-font-sans`) with system monospace (`--rw-font-mono`) for IDs, timestamps, service names, and JSON payloads.
- **Icons**: `lucide-react`.

## 2. Data Integrity & API Contract
- Show only data actually returned by the backend API (`http://localhost:8000` via Vite proxy or `VITE_API_BASE_URL` in `src/config.js`). Never fabricate metrics, evidence, or findings.
- Clearly mark unfinished capabilities (`Hypothesis Generation & Execution`, `Validation & Contradiction Checks`, `Reports` export, live API connectors, `Settings` workspace config) as `In Development` or `Coming Soon`.
- Single HTTP client (`src/api/client.js`) with `credentials: "omit"`.
- `POST /api/incidents/{id}/investigate` has no short client timeout so long-running workflows can complete; errors log to `console.error` and display HTTP status plus response body text.
- `POST /api/incidents` never sends `status`.
- `reliability_score` from evidence endpoints is parsed from string to number.
