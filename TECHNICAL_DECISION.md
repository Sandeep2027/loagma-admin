# Technical Decision: Enum-Based Stage Management with Configurable Flows

## Decision

We implemented the job application pipeline using **Python enums for stages and job types** combined with a **configurable `STAGE_FLOWS` dictionary** that defines valid stage progressions per job type, rather than hardcoding linear workflows or using a separate workflow engine.

## Context

The system needs to support different hiring pipelines for different roles:
- **Software**: Applied → Screening → Phone Interview → Technical Interview → Onsite → Offer → Hired
- **Sales**: Applied → Screening → Phone Interview → Onsite → Offer → Hired
- **Design**: Applied → Screening → Phone Interview → Portfolio Review → Onsite → Offer → Hired
- **Other**: Simple 3-stage flow

We needed a solution that:
1. Enforces type safety at the database and API level
2. Allows easy extension for new job types
3. Provides UI guidance for valid transitions
4. Doesn't require a heavy workflow engine
5. Maintains audit trail of all stage changes

## Alternatives Considered

### 1. Hardcoded Linear Workflow
```python
# Simple ordered list
STAGES = ['applied', 'screening', 'interview', 'offer', 'hired']
```
**Pros**: Simple, easy to understand
**Cons**: Can't handle different flows per job type; forces all roles through same pipeline

### 2. Database-Driven Workflow Engine
Separate `Workflow`, `WorkflowStep`, `WorkflowTransition` tables with a state machine library.
**Pros**: Maximum flexibility, visual workflow editor possible
**Cons**: Over-engineering for this scope; adds complexity; requires migrations for changes; harder to test

### 3. String-Based Stages with Application-Level Validation
Store stages as strings, validate transitions in business logic.
**Pros**: Flexible
**Cons**: No type safety; typos cause runtime errors; no IDE autocomplete; harder to refactor

### 4. Enum + Configurable Flows (Chosen)
```python
class ApplicationStage(str, Enum):
    APPLIED = "applied"
    SCREENING = "screening"
    PHONE_INTERVIEW = "phone_interview"
    # ...

STAGE_FLOWS = {
    JobType.SOFTWARE: [
        ApplicationStage.APPLIED,
        ApplicationStage.SCREENING,
        ApplicationStage.PHONE_INTERVIEW,
        ApplicationStage.TECHNICAL_INTERVIEW,
        ApplicationStage.ONSITE_INTERVIEW,
        ApplicationStage.OFFER,
        ApplicationStage.HIRED,
    ],
    # ...
}
```
**Pros**: Type safety, IDE support, easy to extend, self-documenting, lightweight
**Cons**: Flows defined in code (not DB); transitions not strictly enforced at DB level

## Why This Decision

### 1. Type Safety Across the Stack
- **Database**: SQLAlchemy `Enum` column with native enum support (PostgreSQL) or CHECK constraint (SQLite)
- **API**: Pydantic validates incoming stage values against the enum
- **Frontend**: TypeScript-like autocomplete when using the same values
- **Refactoring**: Renaming a stage is a single find-and-replace

### 2. Self-Documenting Code
The `STAGE_FLOWS` dictionary serves as living documentation. A new developer can understand all supported pipelines by reading one file.

### 3. Extensibility Without Migrations
Adding a new job type (e.g., `JobType.MARKETING`) requires only:
1. Add to `JobType` enum
2. Add entry to `STAGE_FLOWS`
No database migration needed.

### 4. Audit Trail Compatibility
The `StageHistory` model stores `from_stage` and `to_stage` as the same enum, ensuring historical data remains valid even if flows change.

### 5. UI Guidance Without Enforcement
The frontend can fetch `STAGE_FLOWS` to show "suggested next stages" in the stage change modal, but the API allows any transition (e.g., moving from Offer back to Technical Interview for a re-interview). This matches real-world hiring where processes aren't perfectly linear.

### 6. Lightweight
~50 lines of configuration replaces what would be 5+ database tables and a workflow engine.

## Trade-offs Accepted

| Trade-off | Mitigation |
|-----------|------------|
| Flows in code, not DB | Changes require deploy; acceptable for admin-controlled config |
| No DB-enforced transition rules | API could add validation later if needed; audit trail catches mistakes |
| Adding stage = code change + migration | Alembic migration for enum is straightforward |

## Future Evolution

If requirements grow, this design allows incremental enhancement:
1. **Add transition validation**: Check `STAGE_FLOWS[job.job_type]` in the stage change endpoint
2. **Move flows to DB**: Create `JobStageConfig` model (already exists in models.py for this purpose)
3. **Add conditions**: Extend `STAGE_FLOWS` to include rules (e.g., "require note before moving to Offer")
4. **Visual editor**: Build UI that edits the `JobStageConfig` table

The enum foundation makes all of these possible without rewriting the data model.