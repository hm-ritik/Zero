# DSA Contest Platform: Architecture (Phase 1)

Status: proposed, awaiting approval. All capacity figures are **targets or estimates**, not measurements.

## 0. Assumptions and key decisions

**Assumptions** (change any of these before Phase 2):

- One shared window, 6 PM to midnight IST. There is no personal countdown per user.
- A user may enter all three categories on the same day.
- v1 judging compares output token by token. Problems with several valid answers need custom checkers, which come later.
- No plagiarism detection or proctoring in v1.

| Decision | Choice | Why |
|---|---|---|
| Shape | Modular monolith plus a separate judge | One codebase to learn and deploy. The judge is split out because it runs hostile code. |
| Sandbox | Our own Python worker driving **isolate 2.x** | See section 7. |
| Queue | Redis Streams with consumer groups, plus a Postgres outbox | Acknowledgement and reclaim of stuck jobs, without adding a broker. |
| Source of truth | PostgreSQL | Redis holds only data that can be rebuilt or safely lost. |
| Contest state | Computed from timestamps | No cron job has to fire at exactly 6 PM. |
| Live results | Polling with backoff | Simpler to scale than WebSockets. Can be added later. |

## 1. System architecture

The system has five runtime roles.

1. **Nginx**: TLS, static React files, rate limits, load balancing, short leaderboard cache.
2. **API** (FastAPI, stateless): auth, contests, submissions, admin.
3. **App worker** (same image as the API): outbox relay, result consumer, leaderboard updates, email, scheduler.
4. **Judge worker** (separate host and image): compiles and runs code.
5. **Data stores**: PostgreSQL, Redis, S3-compatible storage for test files and attachments.

The important boundary: **the judge has no database credentials**. It reads jobs from Redis, reads test files with a read-only storage key, and writes results back to Redis. A sandbox escape therefore does not hand over user data directly. A compromised judge could still forge results and read tests, so it is treated as untrusted and its messages are validated.

The notification service is a module in the app worker, not a separate service. The admin dashboard is a lazy-loaded route group in the same React app, protected on the server.

## 2. Architecture diagram

```mermaid
flowchart LR
  B[Browser: React + Monaco] --> N[Nginx]
  N --> A[FastAPI replicas]
  A --> P[(PostgreSQL)]
  A --> R[(Redis)]
  A --> S[(Object storage)]
  W[App worker] --> P
  W --> R
  W --> M[Email provider]
  subgraph Judge host: private network
    J[Judge worker] --> X[isolate sandboxes]
  end
  J <-->|jobs and results| R
  J -->|read-only tests| S
```

**Life of a submission**

```mermaid
sequenceDiagram
  participant U as Browser
  participant A as API
  participant DB as Postgres
  participant W as App worker
  participant Q as Redis Streams
  participant J as Judge
  U->>A: POST submission (Idempotency-Key)
  A->>DB: one transaction: submission + outbox row
  A-->>U: 202 QUEUED
  W->>DB: read outbox
  W->>Q: publish job
  J->>Q: claim job
  J->>J: compile and run in sandbox
  J->>Q: progress and result
  W->>Q: consume result
  W->>DB: save result and score (one transaction)
  W->>Q: update leaderboard, ack
  U->>A: GET status (polling)
```

The **outbox** matters. Writing to Postgres and then to Redis as two separate steps can lose a job if the process dies between them. Delivery is at-least-once, so the result consumer must be idempotent: a result for an already finished submission is ignored.

## 3. Database design

```mermaid
erDiagram
  users ||--|| user_profiles : has
  users ||--o{ refresh_tokens : owns
  users ||--o{ contest_participants : joins
  contests ||--o{ contest_participants : has
  contests ||--o{ contest_problems : contains
  problems ||--o{ problem_versions : versions
  problem_versions ||--o{ contest_problems : used_in
  problem_versions ||--o{ problem_test_cases : has
  users ||--o{ submissions : makes
  contest_problems ||--o{ submissions : receives
  submissions ||--o{ submission_results : per_test
  contests ||--o{ contest_leaderboards : ranks
  users ||--o{ contest_leaderboards : appears
  users ||--|| user_statistics : has
  users ||--o{ user_queries : raises
  user_queries ||--o{ query_responses : gets
  users ||--o{ notifications : receives
  users ||--o{ admin_audit_logs : acts
```

| Table | Key columns and constraints |
|---|---|
| users | id UUID, unique lower(email), unique lower(username), password_hash, role, is_active, email_verified_at |
| refresh_tokens | token_hash unique, family_id, expires_at, used_at, revoked_at |
| contests | category, contest_date, starts_at, ends_at, admin_status (DRAFT, PUBLISHED, CANCELLED), finalized_at; unique(category, contest_date) where not cancelled |
| problem_versions | problem_id, version, statement, formats, constraints, samples, limits, max_marks; immutable once used |
| problem_test_cases | version_id, ordinal, weight, is_sample, input_key, output_key, sha256 |
| contest_problems | contest_id, position (1 to 3), version_id, points; unique(contest_id, position) |
| submissions | user_id, contest_problem_id, language, source, status, score, received_at; unique(user_id, idempotency_key) |
| submission_results | submission_id, test_id, verdict, time_ms, memory_kb; no stored program output |
| contest_leaderboards | PK(contest_id, user_id), total, per-problem JSON, final_score_at, first_success_at |
| outbox | id, topic, payload, published_at |

`problem_versions` and `outbox` are additions to your list. Versioning means editing a problem never changes what past contestants were scored against.

Main indexes: submissions(user_id, received_at desc), submissions(contest_problem_id, user_id, score desc), a partial index on unpublished outbox rows, and contest_leaderboards(contest_id, total desc, final_score_at, first_success_at). Timestamps are `timestamptz` in UTC. History is archived or soft-deleted; cascades apply only to owned child rows such as tokens.

## 4. Project structure

```
contest-platform/
├── backend/
│   ├── app/
│   │   ├── core/            # config, security, logging, db, redis
│   │   ├── modules/
│   │   │   ├── auth/        # router, schemas, service, repository, models
│   │   │   ├── users/
│   │   │   ├── contests/
│   │   │   ├── problems/
│   │   │   ├── submissions/
│   │   │   ├── leaderboard/
│   │   │   ├── queries/
│   │   │   ├── notifications/
│   │   │   └── admin/
│   │   ├── workers/         # outbox, results, scheduler, email
│   │   └── main.py
│   ├── alembic/
│   └── tests/{unit,integration,security}/
├── judge/                   # worker, sandbox, languages, compare, tests
├── contracts/               # job and result schemas shared by app and judge
├── frontend/src/{app,features,components,lib}/
├── infra/{nginx,compose,monitoring,scripts}/
├── loadtests/
├── .github/workflows/
├── ARCHITECTURE.md
└── DEVELOPMENT.md
```

Routes call services, services call repositories. A module uses another module only through its service, which prevents circular imports.

## 5. API specification

Base path `/api/v1`. Errors are `{code, message, request_id}`. Lists use cursor pagination. Request and response schemas are defined with each phase and published through OpenAPI.

| Method and path | Access | Purpose |
|---|---|---|
| POST /auth/register, /auth/login | public | Create account, sign in |
| POST /auth/refresh, /auth/logout | cookie | Rotate or revoke session |
| POST /auth/verify-email, /auth/forgot-password, /auth/reset-password | public | Email flows |
| GET, PATCH /me | user | Own account and profile |
| GET /me/dashboard, /me/history | user | Statistics and history |
| GET /contests, /contests/{id} | user | List and detail |
| POST /contests/{id}/join | user | Register participation |
| GET /contests/{id}/problems/{pos} | participant | Statement and samples only |
| POST /contests/{id}/problems/{pos}/runs | participant | Run samples (202) |
| GET /runs/{id} | owner | Run output |
| POST /contests/{id}/problems/{pos}/submissions | participant | Submit (202) |
| GET /submissions, /submissions/{id} | owner | History and verdict |
| GET /contests/{id}/leaderboard | user | Ranked page plus own rank |
| GET /rankings/daily | user | Daily rankings |
| POST, GET /queries; GET /queries/{id} | user, owner | Support queries |
| GET /admin/stats, /admin/audit-logs | admin | Overview and audit |
| GET, PATCH /admin/users/{id}; GET /admin/users | admin | Manage users |
| PUT /admin/users/{id}/role | super admin | Assign roles |
| CRUD /admin/problems, /admin/contests | admin | Content management |
| POST /admin/contests/{id}/publish, /cancel | admin | Lifecycle |
| POST /admin/problems/{id}/tests | admin | Upload hidden tests |
| GET /admin/queries; POST /admin/queries/{id}/responses; PATCH /admin/queries/{id} | admin | Handle queries |
| GET /health/live, /health/ready | internal | Probes |

Past problems become readable after the contest ends. Hidden tests are never returned by any participant route.

## 6. Contest lifecycle

The admin state is stored; the public state is computed on the server:

```mermaid
stateDiagram-v2
  [*] --> DRAFT
  DRAFT --> UPCOMING: publish
  UPCOMING --> ACTIVE: now reaches starts_at
  ACTIVE --> ENDED: now reaches ends_at
  UPCOMING --> CANCELLED
  ACTIVE --> CANCELLED
```

- 6 PM IST is 12:30 UTC. Midnight IST is 18:30 UTC.
- A submission is accepted if `starts_at <= received_at < ends_at`, using server time.
- A submission received at 11:59:59 still counts, however long judging takes.
- After the end, the worker waits for that contest's queue to drain, then sets `finalized_at` and writes final ranks.
- Publishing requires three problems, each with samples and weighted hidden tests.
- An admin prepares contests ahead of time. The scheduler alerts when fewer than three days are stocked. It never invents content.

**Scoring.** A problem score is `points × passed_weight / total_weight`, stored as integer hundredths. Your best score per problem counts. Ties go to the earlier `received_at` of the submission that produced the final total, then the earlier first scoring submission. Both rules are configurable per contest.

**Leaderboard.** A Redis sorted set holds one number per user that encodes (score, final time, first success time), so rank lookup is O(log N). The score row is updated in Postgres under a row lock first. Redis is updated from that row and can be rebuilt from Postgres at any time.

## 7. Judging architecture

**Sandbox evaluation**

| Option | Verdict |
|---|---|
| Judge0 | Not chosen. It depends on isolate 1.x and cgroup v1 ([issue #543](https://github.com/judge0/judge0/issues/543)); the [cgroup v2 upgrade PR](https://github.com/judge0/judge0/pull/608) appears not yet merged. It also had a critical [sandbox escape](https://osv.dev/vulnerability/CVE-2024-28185) in 2024, since patched. |
| **isolate 2.x + own worker** | **Chosen.** Small, contest-oriented, supports cgroup v2, and teaches you the most. You own the worker's security. |
| Firecracker | Strongest isolation, but needs KVM and much more operational work. A later hardening step. |

**Per submission**

1. Claim the job; fetch test files (cached on disk by SHA-256).
2. Compile inside a sandbox with its own CPU, memory, process and output limits.
3. Run each test in a freshly initialised box: no network, CPU and wall-clock limits, cgroup memory limit, process cap, file size cap, clean environment.
4. Compare output **outside** the sandbox. Expected outputs never enter it.
5. Destroy the box and publish the result.

**Security rules for the worker**

- Capture output through limited streams. Never follow or execute any file the submission created; this is the class of bug behind the Judge0 escape.
- Dedicated VM, no secrets beyond its limited Redis user and read-only storage key, outbound traffic limited to those two.
- No Docker socket anywhere.
- One concurrent test per dedicated core, so timings stay fair.

**Failures.** A crashed worker's job is reclaimed after a timeout. After three attempts it becomes INTERNAL_ERROR, goes to a dead-letter stream and can be re-judged. "Run" jobs use a separate stream with limited capacity so they cannot starve real submissions.

**Local development** needs Linux with cgroup v2 and a privileged judge container. That is acceptable only on your own machine with your own code. On Windows, expect to use WSL2 or a Linux VM.

## 8. Security architecture

- **Passwords:** Argon2id, starting at 19 MiB, 2 iterations, parallelism 1, tuned on the real server.
- **Access token:** JWT, 15 minutes, kept in memory, never in localStorage.
- **Refresh token:** random opaque value (not a JWT), stored hashed, in an HttpOnly, Secure, SameSite=Strict cookie. It rotates on each use; reuse revokes the whole family.
- **Revocation:** a session ID in the JWT is checked against a Redis denylist.
- **CSRF:** only refresh and logout read the cookie; they also check Origin and a custom header.
- **Authorization:** role and ownership checks on the server for every protected route, with tests for cross-user access.
- **Abuse:** Redis rate limits per IP and account (for example, 5 failed logins per 15 minutes; one submission per problem per 10 seconds). Avoid permanent lockouts, which let attackers lock out others.
- **Content:** sanitised Markdown, strict Content Security Policy, HSTS, CORS allowlist.
- **Uploads:** size and type checks, random object names, private bucket, download as attachment, malware scanning before public launch.
- **Supply chain:** pinned lockfiles, `pip-audit`, `npm audit`, image and secret scanning.
- **Audit log:** append-only for the application's database role.

## 9. Scalability: the 10,000 RPS target

10,000 RPS is a synthetic stress goal. With 5,000 users online it means two requests per user every second, far above normal use. The **real bottleneck is judging**, not HTTP.

**Defined workload** (targets):

| Traffic | Target | p95 goal | Served by |
|---|---|---|---|
| Leaderboard reads | 7,000 RPS | 100 ms | Nginx 2 s cache, then Redis |
| Status polls | 2,000 RPS | 100 ms | Redis |
| Other API reads and writes | 975 RPS | 200 ms | API, Redis, Postgres |
| Submission intake | 25 per second | 300 ms | API, outbox |
| Login (tested separately) | 50 RPS | 500 ms | CPU and memory bound |

Cached responses must not contain per-user data. A user's own rank is a separate request. Authorization is still checked before serving cached content, using an Nginx auth subrequest or short-lived signed access.

**Judge capacity** is roughly `slots needed = submissions per second × average judge seconds`. At an assumed 3 seconds each:

| Scenario | Peak submissions | Judge cores |
|---|---|---|
| 100 users | 0.5 per second | 2 |
| 500 users | 2.5 per second | 8 |
| 5,000 users | 25 per second | 75 |

**Levers, in order:** measure, fix queries and indexes, cache, add API replicas, add PgBouncer, add judge hosts, then read replicas. CDN for static assets.

**Degradation:** if the queue grows, show the queue position, limit "Run", and lengthen polling. If it passes a hard limit, reject new submissions with 503 and Retry-After, never silently. If Redis is down, reads fall back carefully and submissions remain in the outbox. If Postgres is down, submissions are refused.

Load tests use k6 at 100, 1,000 and 5,000 users, then the mix above, recording latency percentiles, errors, CPU, memory, DB connections, Redis, queue depth and judge throughput.

## 10. CI/CD

```mermaid
flowchart LR
  PR[Pull request] --> CI[ci.yml: lint, tests, migrations, build, scans]
  CI --> M[Merge to main]
  M --> ST[deploy-staging.yml: test, build, push by SHA, deploy, smoke]
  ST --> AP[Manual approval]
  AP --> PD[deploy-production.yml: same image, deploy, health check]
```

- Branch protection requires CI to pass.
- **Build once, promote the same image** from staging to production (GitHub Container Registry).
- Approval uses GitHub Environments. Check that your plan supports required reviewers if the repository is private.
- Migrations follow **expand then contract**: add first, deploy code, remove in a later release. Rollback then means redeploying the previous SHA without downgrading the database.
- Zero downtime on one VM: start the new API container, check health, switch Nginx, stop the old one.
- No planned deploys from 6 PM to midnight IST.
- Secrets live in GitHub Environment secrets and on the hosts, never in images or Git.
- Monitoring: JSON logs with request IDs, Prometheus, Grafana, Sentry. Alerts for error rate, latency, queue age, DB connections, judge heartbeat and failed deploys.

## 11. Infrastructure estimate

| Stage | Setup |
|---|---|
| Development | One machine, 8 GB RAM or more |
| Staging | 2 vCPU / 4 GB app VM and 2 vCPU / 4 GB judge VM |
| First launch (up to 500 users) | 4 vCPU / 8 GB app VM, 8 vCPU / 16 GB judge VM, object storage, backups |
| Target scale | Load balancer, about 3 to 6 API nodes of 4 vCPU, managed Postgres (8 vCPU / 32 GB plus replica), Redis with failover, judge hosts totalling about 75 cores |

These are sizing guesses to be corrected by load tests. Prices have not been checked. Back up Postgres daily with point-in-time recovery for production, and practise a restore.

## 12. Roadmap

| Phase | Work | Done when |
|---|---|---|
| 1 | Architecture | You approve this document |
| 2 | Project setup, Compose, basic CI | `docker compose up` gives healthy services and CI passes |
| 3 | Authentication and RBAC | Token rotation and authorization tests pass |
| 4 | Contests and problems | An admin can publish a day's contest; time boundary tests pass |
| 5 | Judge and editor | All verdicts work in three languages; hostile code tests are contained |
| 6 | Leaderboard | Concurrent submission tests give correct ranks; rebuild works |
| 7 | Dashboard and queries | A query reaches the admin by dashboard and email, with retries |
| 8 | Admin panel | All admin actions are authorized and audited |
| 9 | Security and load | Measured report with bottlenecks |
| 10 | Deployment | Staging to production with a rehearsed rollback |

Basic CI moves forward to Phase 2 so every later phase is checked automatically.
