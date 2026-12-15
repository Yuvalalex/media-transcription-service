# 0010. No user accounts; the job id is the key

Status: Accepted (2026-12-15)

## Decision
No authentication. Job ids are UUID4 (122 random bits), so knowing the id is the permission. Rate limiting (10 uploads/min) keys on the connection's peer IP, not `X-Forwarded-For`, because no trusted proxy sits in front.

## Consequences
Both are `TRADE-OFF`s listed in the README with the production alternative (API keys or OAuth; trusted-proxy header parsing). Media files are deleted after processing and results after `RESULT_TTL_HOURS` (24).
