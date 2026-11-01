import asyncio
import json
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from mogzauri.agent.core import INSTRUCTION, stream_reply
from mogzauri.config import Settings

APP_NAME = "mogzauri"

app = FastAPI(title="Mogzauri", description="A simple travel assistant for Georgia.")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

_sessions: dict[tuple[str, str], list[dict]] = {}


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    session_id: str | None = None
    user_id: str = Field(default="guest", min_length=1, max_length=80)


def _api_key() -> str:
    api_key = Settings().groq.API_KEY.strip()
    if not api_key:
        raise HTTPException(
            status_code=503,
            detail="Set GROQ__API_KEY in .env before chatting.",
        )
    return api_key


def _history(user_id: str, session_id: str) -> list[dict]:
    key = (user_id, session_id)
    history = _sessions.get(key)
    if history is None:
        history = [{"role": "system", "content": INSTRUCTION}]
        _sessions[key] = history
    return history


def _sse(payload: dict) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


@app.get("/")
def root() -> dict[str, str]:
    return {"service": APP_NAME, "chat": "POST /chat"}


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/chat")
async def chat(body: ChatRequest) -> StreamingResponse:
    api_key = _api_key()
    session_id = body.session_id or uuid4().hex
    history = _history(body.user_id, session_id)
    history.append({"role": "user", "content": body.message})

    async def events():
        reply = ""
        yield _sse({"type": "session", "session_id": session_id})
        try:
            async with asyncio.timeout(45):
                async for text in stream_reply(history, api_key):
                    reply += text
                    yield _sse({"type": "delta", "text": text})
        except TimeoutError:
            yield _sse(
                {
                    "type": "error",
                    "detail": "The assistant took too long to answer. Try again.",
                }
            )
            return
        except Exception as exc:  # noqa: BLE001 — show model and tool failures in the chat
            yield _sse({"type": "error", "detail": f"Agent failed: {exc}"})
            return
        if not reply.strip():
            yield _sse(
                {
                    "type": "delta",
                    "text": "I could not produce a reply. Try asking again.",
                }
            )
        yield _sse({"type": "done"})

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
