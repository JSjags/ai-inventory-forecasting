-- Notes API queries (epic E08-S2 & E08-S4, FR3, FR4, FR5, TR2, TC1-TC9, SECURITY.md S5).
-- Every query filters by shop_id from the authenticated JWT.

-- name: GetNoteByClientRef :one
SELECT
    note_id, shop_id, raw_text, note_type, extractor, extracted_json, status, client_ref, created_at, confirmed_at
FROM notes
WHERE shop_id = $1
  AND client_ref = $2;

-- name: GetNoteByIDForShop :one
SELECT
    note_id, shop_id, raw_text, note_type, extractor, extracted_json, status, client_ref, created_at, confirmed_at
FROM notes
WHERE shop_id = $1
  AND note_id = $2;

-- name: LockNoteForUpdate :one
SELECT
    note_id, shop_id, raw_text, note_type, extractor, extracted_json, status, client_ref, created_at, confirmed_at
FROM notes
WHERE shop_id = $1
  AND note_id = $2
FOR UPDATE;

-- name: InsertPendingNote :one
INSERT INTO notes (
    shop_id,
    client_ref,
    note_type,
    raw_text,
    status
)
VALUES (
    $1, $2, $3, $4, 'pending'
)
RETURNING
    note_id, shop_id, raw_text, note_type, extractor, extracted_json, status, client_ref, created_at, confirmed_at;

-- name: UpdateNoteDraftForShop :one
UPDATE notes
SET status         = 'drafted',
    extractor      = 'afroxlmr',
    extracted_json = $3
WHERE shop_id = $1
  AND note_id = $2
RETURNING
    note_id, shop_id, raw_text, note_type, extractor, extracted_json, status, client_ref, created_at, confirmed_at;

-- name: MarkNoteConfirmedForShop :one
UPDATE notes
SET status         = 'confirmed',
    extractor      = COALESCE(extractor, 'manual'),
    extracted_json = $3,
    confirmed_at   = now()
WHERE shop_id = $1
  AND note_id = $2
RETURNING
    note_id, shop_id, raw_text, note_type, extractor, extracted_json, status, client_ref, created_at, confirmed_at;

-- name: DiscardNoteForShop :one
UPDATE notes
SET status = 'discarded'
WHERE shop_id = $1
  AND note_id = $2
RETURNING
    note_id, shop_id, raw_text, note_type, extractor, extracted_json, status, client_ref, created_at, confirmed_at;

-- name: ListNotesForShop :many
SELECT
    note_id, shop_id, raw_text, note_type, extractor, extracted_json, status, client_ref, created_at, confirmed_at
FROM notes
WHERE shop_id = sqlc.arg(shop_id)
  AND (sqlc.narg(status_filter)::text IS NULL OR status = sqlc.narg(status_filter)::text)
ORDER BY created_at DESC, note_id DESC
LIMIT sqlc.arg(page_limit);
