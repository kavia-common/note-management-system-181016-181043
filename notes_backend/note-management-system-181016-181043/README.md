# note-management-system-181016-181043

## Notes Backend (FastAPI)

- Base URL: http://localhost:3001
- Docs: http://localhost:3001/docs
- OpenAPI: http://localhost:3001/openapi.json

### Run locally

Prerequisites: Python 3.10+

1. Create and activate a virtual environment (optional but recommended)
2. Install dependencies:
   pip install -r notes_backend/requirements.txt
3. Start the API (port defaults to 3001):
   uvicorn api.main:app --app-dir notes_backend/src --host 0.0.0.0 --port 3001

Alternatively, you can run the module directly:
   python notes_backend/src/api/main.py

Environment variables:
- PORT: Port for the API (default 3001)
- NOTES_DB_PATH: Path to SQLite database file (default: notes_backend/notes.sqlite3)
- CORS_ALLOW_ORIGINS: Comma-separated origins for CORS (default: "*")

### Endpoints Summary

- GET /           Health check
- POST /notes     Create a note
- GET /notes      List notes (filters: search, tag, archived; pagination: page, size)
- GET /notes/{id} Get a note by ID
- PATCH /notes/{id} Update a note
- DELETE /notes/{id} Delete a note

### Example cURL

Create:
curl -sS -X POST http://localhost:3001/notes -H "Content-Type: application/json" -d '{"title":"First","content":"Body","tags":["work","blue"]}'

List:
curl -sS http://localhost:3001/notes?search=First

Get:
curl -sS http://localhost:3001/notes/1

Update:
curl -sS -X PATCH http://localhost:3001/notes/1 -H "Content-Type: application/json" -d '{"archived":true}'

Delete:
curl -sS -X DELETE http://localhost:3001/notes/1 -i
