# 11 — Security and Governance Assessment

## 1. Implemented controls

| Area | Implementation | Evidence |
|---|---|---|
| Password hashing | PBKDF2-HMAC-SHA256, random 16-byte salt, 260,000 iterations, constant-time verify | `backend/app/security.py` |
| JWT auth | HS256 token with `sub`, `email`, `iat`, `exp`, issuer `investwise-ai`; `HTTPBearer` dependency resolves current user | `security.py`, `deps.py` |
| Authorization/user isolation | Every user-owned SQL query filters authenticated `user_id`; Chroma metadata `where={"user_id": ...}`; ownership checks on report downloads/statements/account deletion | Routers/services/vector_store |
| Validation | Pydantic request schemas and query bounds; symbol/FY sanitization; file extension/size/%PDF checks; exchange enum/pattern checks | `schemas.py`, routers/parsers |
| Secrets/config | Environment variables via `config.py`; `.env.example` placeholders; weak-secret startup warning; `/api/system/status` exposes status/flags not keys | `config.py`, `main.py`, `routers/system.py` |
| Prompt defense | System prompts constrain LLM to provided context, treat retrieved PDF text as untrusted data, prohibit guarantees/trades; citation validation; deterministic guard blocks trade requests; LLM never has direct DB/tool credentials in prompts | `llm.py`, `advisory.py`, `agentic_rag.py` |
| Rate limiting & headers | In-memory per-IP limiter in `main.py`; security headers `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Cache-Control` | `main.py` middleware |
| Sensitive data handling | Account/folio/loan/property identifiers masked/hashed; report original paths not returned in import responses; user-scoped directories | `finance_math.py`, services/routers |
| Audit trail | `audit()` writes user/action/detail/IP/timestamp for auth, imports, reports, CRUD, deletes, snapshots etc. | `deps.py`, routers/services |
| No trade execution boundary | Agent guard and product disclaimers; manual record-sale endpoint | `advisory.py`, `portfolio.py`, config |

## 2. Security risks and recommendations

| Risk | Current implementation / problem | Impact | Recommended solution | Priority |
|---|---|---|---|---|
| Weak/default secret risks | `SECRET_KEY` may be placeholder/dev value; startup only warns; JWT signing uses this key | Token forgery if deployed weakly configured | Fail closed in production for weak/missing secret; require >=32 random bytes from secret manager; rotate keys | Critical |
| Client token storage | JWT and user stored in browser `localStorage`; no HttpOnly cookie; no refresh-token rotation evidence | XSS can steal long-lived bearer token | Use secure HttpOnly/SameSite cookies or strict CSP + short-lived tokens + refresh rotation; add session revocation | High |
| No MFA/email verification/account lockout evidence | Password login only; registration returns token immediately | Credential stuffing/account takeover | Add MFA for sensitive actions, email verification, lockout/backoff, session management | High |
| Single-user id boundary relies on coding discipline | Most SQL queries manually include `user_id`; no DB row-level security/central repository enforcement | A missed filter could leak data; no automated query-scope guard beyond tests | Introduce repository/data-access layer enforcing user scope; add query tests/static checks; DB RLS where available | High |
| SQLite/local file exposure | `backend/data/app.db`, reports/statements/cache stored unencrypted on filesystem; single host | Data loss/corruption/insider access; no encryption at rest | Move production to managed DB with encryption/backups; encrypt local files; access controls, retention jobs | High |
| Prompt injection / untrusted content | Prompt-level rules + deterministic tools, but report text/user questions are untrusted; no content filter/formal LLM output enforcement | Model may be manipulated into harmful wording or inconsistent claims; hallucinations still possible if guardrails fail | Keep deterministic facts/authorization outside LLM; add output validation, adversarial tests, content moderation, strict structured outputs, limit retrieval exposure | High |
| Rate limiting per process | `RATE_BUCKETS` dict in memory in one process | Distributed workers bypass limits; memory growth under many IPs; no per-user/route strict limiting | Gateway/Redis shared limiter, per-user quotas, login-specific throttling, alerting | Medium |
| Error exposure | Some routers expose truncated raw exception strings (`str(exc)[:200]`/`240`) from providers/PDFs/LLM | Internal details/PII could leak in responses/logs | Standardized sanitized error codes/messages; redact logs; structured exception handlers | Medium |
| Audit log integrity/coverage | Audit in same SQLite DB, mutable, not append-only; not every read/provider call audited | Tampering/loss; incomplete forensic trace | Central append-only logging with retention/integrity (hash chain/WORM) and full admin review | Medium |
| Report download/file handling | Downloads disabled by default and allowlisted, but SSRF/redirect/size/hash checks are code-level; no malware scan/sandbox | Malicious PDF or host edge case | Keep disabled-by-default + strict allowlist; add parser sandboxing/resource limits, AV scan, external egress proxy | Medium |
| Demo credentials/seeding | `SEED_DEMO=true` development default; demo password in env; warning at startup | Accidental demo exposure/misconfiguration | Force production prohibition/startup assertion; rotate demo creds; never seed in production | Medium |
| Dependency and supply chain | Pinned dependencies but no visible lockfile/SBOM/vulnerability scan/CI policy | Vulnerable packages or typosquatting risk | CI dependency scanning/renovate, lockfile verification, SBOM, secret scanning | Medium |
| Session token lifetime | `ACCESS_TOKEN_EXPIRE_MINUTES=720` default; no refresh/revocation list | Longer exposure window if stolen | Shorter access tokens + refresh rotation, revocation on password change/logout | Medium |

## 3. Governance recommendations

- Define data classification/retention for personal financial records, uploaded statements/reports, chat history, audit logs, caches, and backups; implement retention/deletion automation beyond account deletion.
- Treat LLM providers as data processors: review what prompts/context are sent, redact unnecessary PII, document provider retention/training terms, and support a no-external-LLM deterministic mode by policy.
- Add security testing gates: user isolation regression tests, prompt-injection/LLM fallback tests, upload abuse tests, rate-limit tests, and dependency scanning.
- Separate production/dev configs with fail-closed defaults: disable demo seeding, require strong `SECRET_KEY`, disable report downloads unless explicitly approved, restrict CORS origins.
- Preserve research-only boundary: keep trade execution out of agent tools, enforce deterministic tool allowlists, and document human confirmation flows.
