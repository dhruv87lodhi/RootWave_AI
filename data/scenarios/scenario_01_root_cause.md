# Scenario 1 — Root Cause Analysis (`scenario_01`)

## Summary
The production outage of `checkout-service` (SEV2, 14:12:41–14:50:00 UTC) was caused by a **malformed production ConfigMap value**: `CHECKOUT_DB_POOL_MAX=5O` (using the uppercase letter **`O`** instead of the digit **`0`**), introduced by **PR #1893** and synced to production at **14:11:32 UTC**.

---

## Causal Chain (Backed by the 5 Evidence Files)

1. **Faulty Change (`git_prs.json`, `jira_tickets.json`):**
   - At **14:09:40 UTC**, `PR #1893` was merged into production configuration with a **branch-protection approval bypass** (`CHG-1893`), skipping CODEOWNER review and QA, while CI config validation was skipped due to a path-filter bug.
   - The PR changed `CHECKOUT_DB_POOL_MAX` in the production ConfigMap to `"5O"` (letter `O` instead of `0`).

2. **Config Sync & Pod Crashes (`logs_raw.jsonl`):**
   - At **14:11:32 UTC**, ArgoCD synced ConfigMap `checkout-prod-config` revision 42 from PR #1893.
   - At **14:12:41 UTC**, `checkout-service` pods failed on startup with:
     `ConfigParseError: failed to parse env CHECKOUT_DB_POOL_MAX='5O' as base-10 integer (invalid character 'O')`
   - All **6/6 production pods** entered `CrashLoopBackOff` by **14:14:07 UTC**.

3. **Customer-Facing Impact (`logs_raw.jsonl`, `metrics.csv`):**
   - With `0/6` ready `checkout-service` endpoints, `api-gateway` began returning **HTTP 503/504** errors (~78%–91% `http_503_rate` in `metrics.csv`), while `checkout-service` `cpu_utilization` spiked to ~88%–95% from repeated container restart loops.

4. **Why Staging Was Healthy & `rollout undo` Failed (`logs_raw.jsonl`, `metrics.csv`, `slack_messages.json`, `jira_tickets.json`):**
   - `checkout-staging` kept `CHECKOUT_DB_POOL_MAX=50` (0.0% 503 rate, 6/6 pods healthy), briefly misleading the on-call engineer between 14:17 and 14:25 UTC.
   - Running `kubectl rollout undo` at 14:34 UTC had no effect because the faulty value lived in the decoupled `ConfigMap` (`revision 42`), not the container image/Deployment spec.

5. **Resolution (`git_prs.json`, `slack_messages.json`, `logs_raw.jsonl`, `metrics.csv`):**
   - Revert **PR #1896** (`CHECKOUT_DB_POOL_MAX: "5O"` $\rightarrow$ `"50"`) was merged at **14:40:15 UTC** and synced by ArgoCD at **14:43:10 UTC** (revision 43).
   - After replacing the affected pods, all 6/6 `checkout-service` pods became ready at **14:44:35 UTC**, 503 error rates returned to ~0.05%, and the incident was resolved at **14:50:00 UTC**.

---

## Contributing Factors
- **Branch-protection bypass** on PR #1893 without CODEOWNER approval or QA verification.
- **CI validation gap** caused by a path-filter bug skipping ConfigMap schema validation.
- **Lack of integer/type validation** on ConfigMap values prior to ArgoCD sync.
