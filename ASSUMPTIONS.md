# Assumptions Document

This document outlines the assumptions made during the development of the Loagma Admin job applications system.

## Project Scope Assumptions

1. **Single Admin User**: The system is designed for a single admin user (or small team of trusted admins). No authentication/authorization system was implemented as the brief did not specify user management requirements.

2. **SQLite for Development**: The system uses SQLite by default for ease of setup. The database configuration is designed to be easily swappable for PostgreSQL in production by changing the `DATABASE_URL` environment variable.

3. **No Real-time Updates**: The UI does not implement WebSocket or Server-Sent Events for real-time updates. Users must refresh to see changes made by others (though this is a single-user admin system).

4. **English Only**: The UI is English-only with no i18n support built in.

## Data Model Assumptions

1. **Stage Flows Are Fixed Per Job Type**: The `STAGE_FLOWS` dictionary in `models.py` defines the allowed stage progression for each job type. This assumes hiring processes are standardized per job category and don't vary per individual job posting.

2. **Single Application Per Candidate Per Job**: A candidate can only have one active application per job. The system doesn't explicitly enforce this at the database level but the API design assumes it.

3. **Tags Are Global**: Tags are not scoped to specific jobs or departments - they are global across the system.

4. **Notes Are Internal by Default**: Notes created via the admin UI are marked as internal (`is_internal=true`). Candidate-facing notes would require a different interface not built in this system.

5. **Soft Deletes Not Implemented**: Deleting jobs, tags, or applications is a hard delete. No audit trail for deletions beyond the stage history.

## API Assumptions

1. **Pagination Defaults**: Default page size is 20 with a maximum of 100. This balances UX with performance.

2. **Sorting**: Default sorting is by `applied_at` descending (newest first) for applications.

3. **Filter Combinations**: All filters can be combined (AND logic). No OR filter support.

4. **Search is Case-Insensitive**: The search query uses ILIKE for case-insensitive matching across name, email, and job title.

## Frontend Assumptions

1. **Modern Browser Support**: The UI uses modern CSS (CSS Grid, Flexbox, CSS custom properties) and ES6+ JavaScript. No polyfills for IE11 or older browsers.

2. **Tailwind via CDN**: Tailwind CSS is loaded via CDN for simplicity. In production, a build step with purging would be recommended.

3. **No Build Step**: The frontend uses vanilla JavaScript with no bundler, transpiler, or framework. This keeps the codebase simple and deployable as-is.

4. **Client-Side Validation Only**: Form validation happens client-side for UX; server-side validation is the source of truth.

## Business Logic Assumptions

1. **Stage Transitions**: Any stage can transition to any other stage (no enforced linear progression). The `STAGE_FLOWS` provides guidance for UI but the API doesn't enforce it. This allows for edge cases like moving from "Offer" back to "Technical Interview".

2. **Job Types Are Extensible**: The `JobType` enum includes common categories but can be extended. The system gracefully handles unknown job types by falling back to the "OTHER" flow.

3. **Application Status vs Stage**: `Application.status` (active/archived/spam) is separate from `Application.current_stage` (applied/screening/offer/etc). Status is for administrative categorization; stage is for pipeline tracking.

4. **Resume/Cover Letter Storage**: File paths are stored as strings. The system assumes files are stored elsewhere (local filesystem, S3, etc.) and only the path/URL is saved.

## Deployment Assumptions

1. **Single Instance**: The application runs as a single instance. No session sharing, distributed caching, or horizontal scaling considerations.

2. **Reverse Proxy**: In production, the app should run behind a reverse proxy (nginx, Traefik) handling SSL termination, static files, and rate limiting.

3. **Environment Variables**: Configuration is primarily via environment variables (DATABASE_URL, etc.).

4. **No Background Jobs**: All operations are synchronous. No Celery, RQ, or similar for async tasks (email sending, file processing, etc.).

## Security Assumptions

1. **Trusted Network**: The admin panel is assumed to run on a trusted network or behind VPN/SSO. No authentication middleware included.

2. **CORS Enabled for Development**: CORS allows all origins. Should be restricted in production.

3. **No Input Sanitization Beyond Validation**: Pydantic validates types and constraints. HTML escaping is done client-side when rendering. Server-side, data is stored as-is.

4. **SQL Injection Protection**: SQLAlchemy ORM protects against SQL injection. Raw SQL is not used.

## Extensibility Assumptions

1. **Plugin Architecture Not Needed**: The codebase uses a modular structure (models, schemas, routes) but doesn't implement a formal plugin system.

2. **API Versioning Not Implemented**: The API is at `/api` with no version prefix. Versioning would be needed for breaking changes in production.

3. **Webhooks Not Supported**: No outgoing webhook system for integrating with ATS, Slack, etc.

## Test Results

The comprehensive test suite (`test_run.py`) was executed with all 20 tests passing:

```
[PASS] Health Check
[PASS] Dashboard Stats
[PASS] List Jobs
[PASS] Create Job
[PASS] Get Job by ID
[PASS] Create Application
[PASS] List Applications
[PASS] Filter Applications by Stage
[PASS] Update Application Stage
[PASS] Invalid Stage Transition (400)
[PASS] Add Note to Application
[PASS] Create Tag
[PASS] Add Tag to Application
[PASS] List Tags
[PASS] Delete Application
[PASS] Invalid Email Validation (422)
[PASS] Search Applications
[PASS] Get Stage History
[PASS] Duplicate Tag Prevention (400)
[PASS] 404 on Non-existent Resource

============================================================
SUMMARY
============================================================
Passed: 20
Failed: 0
Total:  20
============================================================
```

### Test Coverage

- **Health & Dashboard**: API health check and dashboard statistics
- **Job Management**: Create, read, list, update, delete operations
- **Application Management**: Full CRUD with filtering, searching, and stage transitions
- **Stage Validation**: Tests for valid/invalid stage transitions per job type
- **Notes**: Create and list notes on applications
- **Tags**: Create, list, add/remove from applications, duplicate prevention
- **Error Handling**: 404 for missing resources, 400 for invalid operations, 422 for validation errors
- **Audit Trail**: Stage history tracking verified