import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from typing import Iterable, List, Optional

from fastapi import Depends, FastAPI, HTTPException, Path, Query, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from starlette.responses import JSONResponse

# Environment configuration
API_TITLE = "Notes API"
API_DESCRIPTION = (
    "Modern, minimalist REST API for creating, reading, updating, and deleting notes.\n\n"
    "Style: Ocean Professional — clean structure, clear responses, and robust validation."
)
API_VERSION = "1.0.0"
DEFAULT_DB_PATH = os.getenv("NOTES_DB_PATH", os.path.join(os.path.dirname(__file__), "..", "..", "notes.sqlite3"))
DEFAULT_DB_PATH = os.path.abspath(DEFAULT_DB_PATH)

# App initialization with OpenAPI metadata and tags
openapi_tags = [
    {
        "name": "Health",
        "description": "Service liveness and readiness probes.",
    },
    {
        "name": "Notes",
        "description": "Create, read, update, delete notes with optional filtering and pagination.",
    },
]

app = FastAPI(
    title=API_TITLE,
    description=API_DESCRIPTION,
    version=API_VERSION,
    openapi_tags=openapi_tags,
)

# CORS - allow everything for preview environments; restrict in production via env if needed
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv("CORS_ALLOW_ORIGINS", "*").split(","),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- Persistence Layer (SQLite) ---


def _ensure_db_dir(path: str) -> None:
    """Ensure the parent directory of the SQLite DB file exists."""
    parent = os.path.dirname(path)
    if parent and not os.path.exists(parent):
        os.makedirs(parent, exist_ok=True)


def _init_db(conn: sqlite3.Connection) -> None:
    """Initialize DB schema if not present."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            content TEXT NOT NULL,
            tags TEXT DEFAULT '',
            archived INTEGER DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.commit()


@contextmanager
def get_conn(db_path: str = DEFAULT_DB_PATH) -> Iterable[sqlite3.Connection]:
    """Context manager to get a SQLite connection with row factory."""
    _ensure_db_dir(db_path)
    conn = sqlite3.connect(db_path, check_same_thread=False)
    try:
        conn.row_factory = sqlite3.Row
        _init_db(conn)
        yield conn
    finally:
        conn.close()


# --- Pydantic Schemas ---


class NoteBase(BaseModel):
    title: str = Field(..., description="Title of the note", min_length=1, max_length=256)
    content: str = Field(..., description="Body content of the note", min_length=1)
    tags: List[str] = Field(default_factory=list, description="Optional list of tags associated with the note")
    archived: bool = Field(default=False, description="Whether the note is archived")


class NoteCreate(NoteBase):
    # PUBLIC_INTERFACE
    def __init__(self, **data):
        """This is a public constructor for NoteCreate."""
        super().__init__(**data)


class NoteUpdate(BaseModel):
    title: Optional[str] = Field(None, description="Updated title", min_length=1, max_length=256)
    content: Optional[str] = Field(None, description="Updated content", min_length=1)
    tags: Optional[List[str]] = Field(None, description="Updated list of tags")
    archived: Optional[bool] = Field(None, description="Updated archived status")


class Note(NoteBase):
    id: int = Field(..., description="Unique identifier of the note")
    created_at: datetime = Field(..., description="Creation timestamp (UTC)")
    updated_at: datetime = Field(..., description="Last update timestamp (UTC)")

    class Config:
        from_attributes = True


# --- Repository Helpers ---


def _row_to_note(row: sqlite3.Row) -> Note:
    """Convert a sqlite row into a Note object."""
    tags = row["tags"].split(",") if row["tags"] else []
    return Note(
        id=row["id"],
        title=row["title"],
        content=row["content"],
        tags=[t for t in (tag.strip() for tag in tags) if t],
        archived=bool(row["archived"]),
        created_at=datetime.fromisoformat(row["created_at"]),
        updated_at=datetime.fromisoformat(row["updated_at"]),
    )


def _tags_to_str(tags: List[str]) -> str:
    return ",".join([t.strip() for t in tags if t and t.strip()])


# Dependency to acquire db connection per request (reuses context manager)
def get_db():
    with get_conn() as conn:
        yield conn


# --- Routes ---


@app.get("/", tags=["Health"], summary="Health Check")
def health_check():
    """Basic API health check endpoint."""
    return {"message": "Healthy"}


# PUBLIC_INTERFACE
@app.post(
    "/notes",
    response_model=Note,
    status_code=status.HTTP_201_CREATED,
    tags=["Notes"],
    summary="Create a note",
    description="Create a new note with title, content, and optional tags and archive flag.",
    responses={
        201: {"description": "Note created successfully"},
        400: {"description": "Invalid payload"},
    },
)
def create_note(payload: NoteCreate, conn: sqlite3.Connection = Depends(get_db)) -> Note:
    """Create a new note and persist it to the database."""
    now = datetime.utcnow().isoformat()
    try:
        cur = conn.execute(
            """
            INSERT INTO notes (title, content, tags, archived, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (payload.title, payload.content, _tags_to_str(payload.tags), int(payload.archived), now, now),
        )
        conn.commit()
        note_id = cur.lastrowid
        row = conn.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()
        return _row_to_note(row)
    except sqlite3.DatabaseError as e:
        raise HTTPException(status_code=500, detail=f"Database error: {e}") from e


# PUBLIC_INTERFACE
@app.get(
    "/notes/{note_id}",
    response_model=Note,
    tags=["Notes"],
    summary="Get a note by ID",
    description="Retrieve a single note by its unique identifier.",
    responses={
        200: {"description": "Note retrieved"},
        404: {"description": "Note not found"},
    },
)
def get_note(
    note_id: int = Path(..., description="ID of the note", ge=1),
    conn: sqlite3.Connection = Depends(get_db),
) -> Note:
    """Get an existing note by ID."""
    row = conn.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Note not found")
    return _row_to_note(row)


class NotesListResponse(BaseModel):
    items: List[Note] = Field(..., description="List of notes for the current page")
    total: int = Field(..., description="Total number of notes matching the filters")
    page: int = Field(..., description="Current page number (1-indexed)")
    size: int = Field(..., description="Page size")


# PUBLIC_INTERFACE
@app.get(
    "/notes",
    response_model=NotesListResponse,
    tags=["Notes"],
    summary="List notes",
    description=(
        "List notes with optional filters and pagination.\n\n"
        "Supported filters:\n"
        "- search: search in title or content\n"
        "- tag: filter by tag (single)\n"
        "- archived: filter by archived status\n"
    ),
)
def list_notes(
    search: Optional[str] = Query(None, description="Search phrase in title or content", min_length=1),
    tag: Optional[str] = Query(None, description="Filter by a single tag", min_length=1),
    archived: Optional[bool] = Query(None, description="Filter by archived status"),
    page: int = Query(1, description="Page number (1-indexed)", ge=1),
    size: int = Query(20, description="Page size", ge=1, le=100),
    conn: sqlite3.Connection = Depends(get_db),
) -> NotesListResponse:
    """List notes with optional filtering and pagination."""
    where_clauses = []
    params: List[object] = []

    if search:
        where_clauses.append("(title LIKE ? OR content LIKE ?)")
        like = f"%{search}%"
        params.extend([like, like])
    if tag:
        # naive contains; tags are stored comma-separated
        where_clauses.append("((',' || tags || ',') LIKE ?)")
        params.append(f"%,{tag},%")
    if archived is not None:
        where_clauses.append("archived = ?")
        params.append(int(archived))

    where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""

    # Count
    count_row = conn.execute(f"SELECT COUNT(*) as cnt FROM notes {where_sql}", params).fetchone()
    total = int(count_row["cnt"]) if count_row else 0

    # Pagination
    offset = (page - 1) * size
    rows = conn.execute(
        f"""
        SELECT * FROM notes
        {where_sql}
        ORDER BY updated_at DESC
        LIMIT ? OFFSET ?
        """,
        (*params, size, offset),
    ).fetchall()

    items = [_row_to_note(r) for r in rows]
    return NotesListResponse(items=items, total=total, page=page, size=size)


# PUBLIC_INTERFACE
@app.patch(
    "/notes/{note_id}",
    response_model=Note,
    tags=["Notes"],
    summary="Update a note",
    description="Partially update a note by ID; only provided fields will be updated.",
    responses={
        200: {"description": "Note updated"},
        404: {"description": "Note not found"},
    },
)
def update_note(
    note_id: int = Path(..., description="ID of the note to update", ge=1),
    payload: NoteUpdate = ...,
    conn: sqlite3.Connection = Depends(get_db),
) -> Note:
    """Partially update a note and return the updated entity."""
    row = conn.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Note not found")

    current = _row_to_note(row)
    new_title = payload.title if payload.title is not None else current.title
    new_content = payload.content if payload.content is not None else current.content
    new_tags = payload.tags if payload.tags is not None else current.tags
    new_archived = payload.archived if payload.archived is not None else current.archived

    now = datetime.utcnow().isoformat()
    try:
        conn.execute(
            """
            UPDATE notes
            SET title = ?, content = ?, tags = ?, archived = ?, updated_at = ?
            WHERE id = ?
            """,
            (new_title, new_content, _tags_to_str(new_tags), int(bool(new_archived)), now, note_id),
        )
        conn.commit()
        updated = conn.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()
        return _row_to_note(updated)
    except sqlite3.DatabaseError as e:
        raise HTTPException(status_code=500, detail=f"Database error: {e}") from e


# PUBLIC_INTERFACE
@app.delete(
    "/notes/{note_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["Notes"],
    summary="Delete a note",
    description="Delete a note by its ID.",
    responses={
        204: {"description": "Note deleted"},
        404: {"description": "Note not found"},
    },
)
def delete_note(
    note_id: int = Path(..., description="ID of the note to delete", ge=1),
    conn: sqlite3.Connection = Depends(get_db),
) -> JSONResponse:
    """Delete a note by ID."""
    row = conn.execute("SELECT id FROM notes WHERE id = ?", (note_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Note not found")

    try:
        conn.execute("DELETE FROM notes WHERE id = ?", (note_id,))
        conn.commit()
    except sqlite3.DatabaseError as e:
        raise HTTPException(status_code=500, detail=f"Database error: {e}") from e

    return JSONResponse(status_code=status.HTTP_204_NO_CONTENT, content=None)


# --- App Startup Helper to run on port 3001 in preview environments ---
def _get_port() -> int:
    try:
        return int(os.getenv("PORT", "3001"))
    except ValueError:
        return 3001


if __name__ == "__main__":
    # Allow running as a script for local dev: python main.py
    import uvicorn

    uvicorn.run("api.main:app", host="0.0.0.0", port=_get_port(), reload=False)
