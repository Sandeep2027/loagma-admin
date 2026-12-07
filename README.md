# Loagma Admin - Job Applications Management System

A production-ready admin system for managing job applications, built with **FastAPI**, **SQLAlchemy**, **Jinja2**, and **Tailwind CSS**.

## Features

- **Dashboard** - Real-time stats, pipeline visualization, recent activity
- **Applications Management** - List, filter, search, paginate, and view applications
- **Stage Transitions** - Move candidates through hiring stages with audit trail
- **Internal Notes** - Add and manage notes on applications
- **Tagging System** - Organize candidates with customizable tags
- **Job Management** - Create, edit, and manage job postings
- **Responsive UI** - Clean, modern interface that works on desktop and mobile

## Tech Stack

| Layer | Technology |
|-------|------------|
| Backend | FastAPI (Python 3.11+) |
| Database | SQLAlchemy 2.0 + SQLite (PostgreSQL ready) |
| Validation | Pydantic v2 |
| Templates | Jinja2 |
| Styling | Tailwind CSS (CDN) |
| Icons | Inline SVG |

## Project Structure

```
loagma-admin/
├── app/
│   ├── __init__.py
│   ├── main.py              # FastAPI app, routes, lifespan
│   ├── database/
│   │   └── database.py      # DB config, session management
│   ├── models/
│   │   └── models.py        # SQLAlchemy models & enums
│   ├── schemas/
│   │   └── schemas.py       # Pydantic request/response models
│   ├── api/
│   │   └── routes.py        # REST API endpoints
│   ├── templates/
│   │   ├── base.html        # Base layout with navigation
│   │   ├── dashboard.html   # Dashboard with charts
│   │   ├── applications.html # Applications list with filters
│   │   ├── application_detail.html # Detail view with modals
│   │   ├── jobs.html        # Job management
│   │   └── tags.html        # Tag management
│   └── static/              # Static assets (empty, using CDN)
├── requirements.txt
├── ASSUMPTIONS.md
├── TECHNICAL_DECISION.md
├── DIFFERENTLY.md
└── README.md
```

## Quick Start

### Prerequisites

- Python 3.11+
- pip

### Installation

```bash
# Clone or navigate to the project
cd loagma-admin

# Create virtual environment
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Run the application
python -m app.main
```

The app will be available at **http://localhost:8000**

### API Documentation

- **Swagger UI**: http://localhost:8000/docs
- **ReDoc**: http://localhost:8000/redoc

## Configuration

Environment variables (create a `.env` file or export in shell):

| Variable | Default | Description |
|----------|---------|-------------|
| `DATABASE_URL` | `sqlite:///./loagma.db` | SQLAlchemy database URL |
| `DEBUG` | `true` | Enable debug mode |

### PostgreSQL in Production

```bash
export DATABASE_URL="postgresql://user:password@localhost:5432/loagma"
```

The database schema uses native enums on PostgreSQL for type safety.

## API Endpoints

### Dashboard
- `GET /api/dashboard/stats` - Dashboard statistics

### Jobs
- `GET /api/jobs` - List jobs (paginated)
- `POST /api/jobs` - Create job
- `GET /api/jobs/{id}` - Get job
- `PUT /api/jobs/{id}` - Update job
- `DELETE /api/jobs/{id}` - Delete job

### Applications
- `GET /api/applications` - List applications (filterable, paginated)
- `POST /api/applications` - Create application
- `GET /api/applications/{id}` - Get application with details
- `PATCH /api/applications/{id}/stage` - Change stage
- `GET /api/applications/{id}/notes` - Get notes
- `POST /api/applications/{id}/notes` - Add note
- `DELETE /api/notes/{id}` - Delete note
- `POST /api/applications/{id}/tags/{tag_id}` - Add tag
- `DELETE /api/applications/{id}/tags/{tag_id}` - Remove tag

### Tags
- `GET /api/tags` - List all tags
- `POST /api/tags` - Create tag
- `GET /api/tags/{id}` - Get tag
- `PUT /api/tags/{id}` - Update tag
- `DELETE /api/tags/{id}` - Delete tag

## Application Filters

The applications list supports:
- `search` - Search name, email, job title
- `stage` - Filter by current stage
- `job_id` - Filter by job
- `status` - Filter by application status
- `tag_ids` - Filter by tags (comma-separated)
- `date_from` / `date_to` - Applied date range
- `sort_by` / `sort_order` - Sorting
- `page` / `page_size` - Pagination

## Stage Flows

Different job types have different hiring pipelines:

| Job Type | Stages |
|----------|--------|
| Software | Applied → Screening → Phone → Technical → Onsite → Offer → Hired |
| Sales | Applied → Screening → Phone → Onsite → Offer → Hired |
| Design | Applied → Screening → Phone → Portfolio → Onsite → Offer → Hired |
| Other | Applied → Interview → Offer → Hired |

Terminal stages: `hired`, `rejected`, `withdrawn`

## Data Models

Key entities:
- **Job** - Job postings with type, department, requirements
- **Application** - Candidate application with stage, status, resume, cover letter
- **Note** - Internal or candidate-facing notes
- **Tag** - Color-coded labels for organization
- **StageHistory** - Audit trail of all stage changes
- **JobStageConfig** - Configurable stage flows per job type (extensible)

## Development

### Running with Auto-reload

```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

### Database

The SQLite database (`loagma.db`) is created automatically on first run with seed data:
- 3 sample jobs (Engineering, Sales, Design)
- 6 default tags

### Adding a New Job Type

1. Add to `JobType` enum in `app/models/models.py`
2. Add stage flow to `STAGE_FLOWS` dictionary
3. No database migration needed (enum values stored as strings)

## Production Deployment

### Using Docker

```dockerfile
FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

### With Gunicorn

```bash
gunicorn app.main:app -w 4 -k uvicorn.workers.UvicornWorker --bind 0.0.0.0:8000
```

### Behind Nginx (Recommended)

```nginx
server {
    listen 80;
    server_name your-domain.com;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
    }
}
```

## Security Notes

⚠️ **This is an admin panel with no authentication by design** (assumes trusted network/VPN).

For production, add:
- Authentication middleware (JWT, OAuth2, or session-based)
- Role-based access control
- HTTPS/TLS termination
- Rate limiting
- Restricted CORS origins

## License

Built for the Loagma Founding Engineer Take-Home Assessment.