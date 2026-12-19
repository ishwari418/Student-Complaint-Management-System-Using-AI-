# CampusCare

CampusCare is a privacy-first college complaint management platform built with React, TypeScript, Tailwind CSS, FastAPI, SQLAlchemy, PostgreSQL, OpenAI, and MCP.

## Features

- Student, super-admin, and department-staff authentication and dashboards
- Privacy-protected complaint submission with identity-sharing consent
- Complaint categories, attachments, status history, assignments, and resolution evidence
- Backend-enforced role, department, and identity authorization
- AI-assisted classification, priority recommendations, duplicate detection, and chat assistants
- Controlled MCP tools, notifications, audit logs, exports, and analytics

## Local development

### Backend

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy ..\.env.example ..\.env
python -m uvicorn app.main:app --reload --port 8000
```

For PostgreSQL, set `DATABASE_URL` in `.env`. For local testing, the test suite uses isolated SQLite automatically.
Set `OPENAI_API_KEY` in the root `.env` after creating a new key in the OpenAI dashboard. Never commit `.env` or paste API keys into source code, chat, or frontend variables.

```powershell
python -m pytest -q
```

### Frontend

From the CampusCare project root:

```powershell
npm run dev
```

Or run it from `frontend` directly. If dependencies are not installed yet, run `npm install` there once.
Open `http://localhost:5173`. The Vite development server proxies `/api` to `http://127.0.0.1:8000`.

## Database setup

Create the PostgreSQL database and run Alembic:

```powershell
cd backend
alembic upgrade head
```

The application also seeds reference data and an initial super administrator through its setup process. Set a strong `SECRET_KEY` and never commit `.env`.

## Production build

```powershell
npm run build
```

The generated `frontend/dist` directory can be hosted by S3/CloudFront or another static host.

## AWS deployment notes

- Store the FastAPI backend on one appropriately sized EC2 instance, App Runner service, or container service.
- Keep PostgreSQL private and allow access only from the backend.
- Use a private S3 bucket for complaint attachments and short-lived presigned URLs.
- Host the React build in S3 behind CloudFront when this fits account pricing and Free Tier eligibility.
- Store secrets in AWS Secrets Manager or the compute service's secret/environment mechanism; do not place them in Vite variables.
- Do not enable an always-on Redis or separate worker cluster for the initial deployment.
- Configure CloudFront, ALB or API gateway, HTTPS certificates, CORS, database backups, and AWS budget alerts.
- Check account-specific AWS pricing and Free Tier eligibility before creating resources.
