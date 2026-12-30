import json
import logging
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

from app.dependencies import get_workspace, rate_limit
from app.schemas import ChatRequest, ChatResponse
from app.services.providers import ProviderError
from app.services.rag import answer_events

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/chat", tags=["chat"], dependencies=[Depends(rate_limit("question"))])


def _events(request: ChatRequest, workspace: str) -> AsyncIterator[dict]:
    question = request.question.strip()
    if not question:
        raise HTTPException(400, "Question is empty.")
    history = [(turn.question, turn.answer) for turn in request.history]
    return answer_events(workspace, question, history, request.document_ids)


@router.post("", response_model=ChatResponse)
async def chat(request: ChatRequest, workspace: str = Depends(get_workspace)):
    """Ask a question and get the complete answer."""
    *_, done = [event async for event in _events(request, workspace)]
    return done


@router.post("/stream")
async def chat_stream(request: ChatRequest, workspace: str = Depends(get_workspace)):
    """Ask a question and get the answer while it is written, as server-sent events.

    Every event is a JSON object with a `type`:
    `status` (what the server is doing), `source` (a passage was cited), `delta` (a piece of the
    answer), then `done` with the same content as `POST /api/chat`, or `error` with a message.
    """
    events = _events(request, workspace)

    def message(event: dict) -> str:
        return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

    async def body() -> AsyncIterator[str]:
        try:
            async for event in events:
                yield message(event)
        except ProviderError as exc:
            yield message({"type": "error", "message": str(exc)})
        except Exception:  # the status line is already sent, so the error has to travel in the stream
            log.exception("answering failed")
            yield message({"type": "error", "message": "Something went wrong on the server. Try again."})

    # X-Accel-Buffering tells an nginx in front of the app to pass each event on at once.
    return StreamingResponse(
        body(), media_type="text/event-stream", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"}
    )
