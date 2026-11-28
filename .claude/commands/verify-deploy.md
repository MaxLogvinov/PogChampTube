---
description: Smoke-test a deployed stand against the main acceptance scenario (register → upload → watch → like & comment)
argument-hint: "[base url, default https://127.0.0.1]"
---

Base URL: $ARGUMENTS (default `https://127.0.0.1`). The certificate is self-signed — use `curl -k`.

Verify, reporting each step as ✅/❌ with the evidence (status code, relevant body excerpt):

1. `docker compose ps` — all long-running services `healthy`, one-shot jobs (migrate, storage-init, seed) exited 0.
2. `infra/scripts/smoke.sh <base url>` passes: TLS redirect, security headers, `/healthz`, `/docs/`,
   closed `/internal`, media 404 without leaks, upload proxy accepts only POST.
3. Only ports 80/443 are published (`docker compose ps --format '{{.Service}} {{.Ports}}'`).
4. Scenario via the API with a cookie jar and `X-Requested-With` header:
   register → login → create video (get presigned POST) → upload a small generated mp4
   (`ffmpeg -f lavfi -i testsrc=duration=5:size=640x360:rate=25 -f lavfi -i sine=duration=5 -shortest`)
   → complete → poll status until `ready` (timeout 120 s) → master playlist and one segment return 200
   → like → comment → video shows likes=1, comments=1.
5. Same video set to private → anonymous request to its segment returns 404.
6. Demo data present: feed returns videos, demo users can log in (credentials from deploy output).

Finish with a short summary and any failing step's likely cause (look at `docker compose logs <svc>`).
