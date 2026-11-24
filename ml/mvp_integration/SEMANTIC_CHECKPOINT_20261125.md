# Semantic night checkpoint — 25 November 2026

The server deployed e23cf2e. Its missing company_id/schema_version repair
revalidated 16 previously failed pairs using cached requests: five ready,
four rejected, seven still failed. Repair dispatched no LLM requests. Five
ready decisions are supported_conditional, not proof of relevant published cards.

All seven remaining failures replayed as offline_cache_miss. This alone does
not prove that their missing requests were never dispatched. The cache recovery
CLI now offers --requeue-unattempted, which checks both attempted markers and
read-only ledger records before requeueing. Any recorded attempt, unreadable
ledger, or dispatch marker leaves the pair for manual reconciliation. Default
recovery remains cache-only and does not requeue incomplete work.

Production candidate audit measured 13,210 current pairs across 366 articles
with candidates (460 registered articles): 469 pairs for companies active in the
last seven days, 12,741 for inactive companies, and 2,217 with nonpositive
priority. Sole reasons: financing 5,142; employer 2,781; country 1,941. Discovery
policy has not been changed. Active contexts affect ordering, not eligibility.

The existing worker should continue unchanged until 25 November 03:00 MSK
(00:00 UTC), under its existing systemd stop timer and ML_LIVE_STOP_AT. This
checkpoint does not renew authorization or extend that deadline. Deploying the
additional recovery CLI requires no worker restart; leave its application until
review unless the shared worker lock can be acquired without interrupting work.

Next review: reconcile incomplete cached requests; inspect accepted pairs and
actual role jobs/cards; measure news/event/company fanout and acceptance; tighten
discovery against extracted event evidence and actual company exposure, with
recall checks. Preserve broad candidate rows for comparison; avoid arbitrary
truncation. Confirm the stop timer fired before authorizing any further paid run.
