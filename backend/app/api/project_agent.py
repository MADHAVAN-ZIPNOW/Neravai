"""The chat working inside the user's chosen folder (desktop app):
- POST /api/chat/project-agent                         streams the events of one message (newline-delimited JSON);
- POST /api/chat/project-agent/{run_id}/tool-result    the desktop app's answer to one tool_request (done, refused, or failed).
See app/services/project_agent.py for how the two fit together."""
import asyncio
import json
from typing import AsyncIterator, Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.api.auth import current_user
from app.api.chat_intent import Turn
from app.petition.services.claude_petition_client import current_model, use_model
from app.services.project_agent import Run, drive

router = APIRouter(prefix="/api/chat", tags=["chat"])
RUNS: Dict[str, Run] = {}
MAX_RUNS_PER_USER = 3


class AgentRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=20000)
    folder: str = Field("", max_length=160, description="what is open, in words: 'a folder named X' or 'one file, X' (a name, never a full path); empty when nothing is chosen yet")
    history: List[Turn] = Field(default_factory=list, max_length=40)
    model: Optional[Literal["sonnet", "opus", "haiku"]] = None


class ToolResult(BaseModel):
    id: str = Field(..., min_length=1, max_length=64)
    ok: bool
    text: str = Field("", max_length=15_000_000)


@router.post("/project-agent")
async def project_agent(request: AgentRequest, user: dict = Depends(current_user)) -> StreamingResponse:
    if sum(1 for run in RUNS.values() if run.user == user["username"]) >= MAX_RUNS_PER_USER:
        raise HTTPException(429, "Too many requests are running. Wait for one to finish.")
    use_model(request.model)
    run = Run(user["username"])
    RUNS[run.id] = run
    task = asyncio.create_task(drive(run, request.message, [t.model_dump() for t in request.history], request.folder, current_model()))

    async def events() -> AsyncIterator[bytes]:
        try:
            yield (json.dumps({"type": "start", "run": run.id}) + "\n").encode()
            while True:
                event = await run.queue.get()
                yield (json.dumps(event, ensure_ascii=False) + "\n").encode()
                if event["type"] in ("done", "error"):
                    return
        finally:  # the app finished, or went away: stop the work and refuse whatever was waiting
            run.close()
            task.cancel()
            RUNS.pop(run.id, None)

    return StreamingResponse(events(), media_type="application/x-ndjson", headers={"Cache-Control": "no-store"})


@router.post("/project-agent/{run_id}/tool-result")
async def tool_result(run_id: str, result: ToolResult, user: dict = Depends(current_user)) -> Dict[str, bool]:
    run = RUNS.get(run_id)
    if run is None or run.user != user["username"]:
        raise HTTPException(404, "That request is no longer running.")
    if not run.answer(result.id, result.ok, result.text):
        raise HTTPException(404, "That tool request is no longer waiting.")
    return {"accepted": True}
