"""The API: log in as a demo user, then ask questions."""

from typing import Annotated

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import AfterValidator, BaseModel, StringConstraints

from app.answer import NOTHING_FOUND, AnswerError, ClaudeWriter, Writer, answer
from app.auth import BadToken, make_token, read_token
from app.config import DEMO_USERS, Settings, load_settings
from app.embed import EmbeddingError
from app.search import Searcher, Version


def _storable(text: str) -> str:
    if "\x00" in text:
        raise ValueError("The question contains a character that is not allowed.")
    return text


Question = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=1000),
    AfterValidator(_storable),
]


class LoginRequest(BaseModel):
    user_id: str


class AskRequest(BaseModel):
    # No user ID here: who is asking comes only from the signed token.
    question: Question
    version: Version = "secure"
    forget_filter: bool = False


class Passage(BaseModel):
    title: str
    text: str


class AskResponse(BaseModel):
    answer: str
    sources: list[str]
    chunks: list[Passage]


def create_app(settings: Settings, searcher: Searcher, writer: Writer | None) -> FastAPI:
    app = FastAPI(title="Row-level secure RAG")
    bearer = HTTPBearer(auto_error=False)

    @app.exception_handler(RequestValidationError)
    def invalid_request(request: Request, error: RequestValidationError):
        # Say what is wrong without repeating what was sent.
        problems = [{"loc": e["loc"], "msg": e["msg"]} for e in error.errors()]
        return JSONResponse({"detail": problems}, status_code=422)

    def current_user(
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    ) -> str:
        try:
            if credentials is None:
                raise BadToken
            return read_token(credentials.credentials, settings.jwt_secret)
        except BadToken:
            raise HTTPException(
                401, "Please log in again.", headers={"WWW-Authenticate": "Bearer"}
            ) from None

    @app.post("/login")
    def login(request: LoginRequest) -> dict[str, str]:
        """Demo only: no password. Anyone can be any demo user."""
        if request.user_id not in DEMO_USERS:
            raise HTTPException(404, "There is no such demo user.")
        return {"token": make_token(request.user_id, settings.jwt_secret)}

    @app.post("/ask")
    def ask(
        request: AskRequest, user_id: Annotated[str, Depends(current_user)]
    ) -> AskResponse:
        try:
            chunks = searcher.search(
                user_id, request.question, request.version, request.forget_filter
            )
        except (EmbeddingError, psycopg.OperationalError):
            raise HTTPException(
                503, "Search is unavailable. Please try again."
            ) from None
        try:
            text = answer(request.question, chunks, writer)
        except AnswerError:
            raise HTTPException(
                502, "The answer service is unavailable. Please try again."
            ) from None

        if text == NOTHING_FOUND:
            # One response for "nothing matched" and "nothing you may see".
            return AskResponse(answer=NOTHING_FOUND, sources=[], chunks=[])
        return AskResponse(
            answer=text,
            sources=list(dict.fromkeys(chunk.title for chunk in chunks)),
            chunks=[Passage(title=chunk.title, text=chunk.text) for chunk in chunks],
        )

    @app.get("/health")
    def health() -> dict[str, str]:
        if not searcher.is_ready():
            raise HTTPException(503, "The database is unavailable.")
        return {"status": "ok"}

    return app


def build() -> FastAPI:
    settings = load_settings()
    writer = ClaudeWriter(settings) if settings.anthropic_api_key else None
    return create_app(settings, Searcher(settings), writer)
