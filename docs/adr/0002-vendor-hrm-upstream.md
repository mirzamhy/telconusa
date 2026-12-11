# HRM implementation is vendored from a separate upstream repository

The HRM track uses `github.com/raphaeladikara/hrm-iak`, which already implements
`contracts/openapi/hrm.yaml`, instead of extending the existing `services/hrm-api`. The code is
vendored into `services/hrm-api/` as a pinned copy of commit `062e1d4` with `UPSTREAM.md` recording
the source, the rsync command, and every local patch, because upstream is still changing and a
copy-once import would drift silently.

Considered options: run the service from its own repo over a URL (breaks `docker compose up`,
CI, and offline demo), or rewrite its features inside this repo (duplicates ~10k lines and the
104 contract tests). Vendoring means upstream's auth, outbox, and event receiver live next to
`services/shared/` without using it; the only contracts between them are the shared secrets and
the event envelope, recorded in `tracks/hrm/integration-spec.md`.
