# 0006. Cancel and delete are separate endpoints

Status: Accepted (2026-12-15)

## Decision
`POST /api/v1/transcriptions/{id}/cancel` stops a job and keeps its record (`cancelled`). `DELETE /api/v1/transcriptions/{id}` removes the record and its files. Cancelling a terminal job is 409 `conflict`.

## Consequences
Clients never guess whether "delete" also stopped work or whether "cancel" lost the record.
