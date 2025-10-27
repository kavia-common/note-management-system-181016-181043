# Notes Backend

FastAPI backend providing CRUD APIs for notes.

- Docs: http://localhost:3001/docs
- OpenAPI: http://localhost:3001/openapi.json

Run locally:
1) pip install -r requirements.txt
2) uvicorn api.main:app --app-dir src --host 0.0.0.0 --port 3001

Environment:
See .env.example for optional variables:
- PORT
- NOTES_DB_PATH
- CORS_ALLOW_ORIGINS
