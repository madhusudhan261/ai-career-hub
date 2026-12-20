# CareerAI-Hub

AI-powered career discovery platform using the IndianAPI Jobs API.

## Features

- Real API job listings
- Job search and filters
- Company browser
- Application links from returned listings
- PDF, DOCX and TXT resume upload
- Local resume skill matching
- FastAPI backend
- SQLite database
- GitHub-ready structure

## Project structure

```text
CareerAI-Hub/
├── setup.py
├── app.py
├── requirements.txt
├── README.md
├── .gitignore
├── start.ps1
├── .streamlit/
│   └── secrets.toml
└── backend/
    ├── main.py
    ├── database.py
    ├── models.py
    └── venv/
```

## API

IndianAPI Jobs API base URL:
`https://jobs.indianapi.in`

Endpoint:
`GET /jobs`

Authentication uses the `x-api-key` request header.

## Run frontend

```powershell
.\backend\venv\Scripts\python.exe -m streamlit run app.py
```

Frontend: `http://localhost:8501`

## Run backend

```powershell
cd backend
..\backend\venv\Scripts\python.exe -m uvicorn main:app --reload
```

Backend: `http://127.0.0.1:8000`

## Security

Your API key is stored in `.streamlit/secrets.toml`, which is excluded by `.gitignore`. Do not commit or publish that file.

## Data note

This project does not generate fake job records. Listings are dependent on the IndianAPI service, your API plan/key and the data returned by the provider.
