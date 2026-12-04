"""Claude writes the petition chat's reply. The rule-built reply (assistant_replies.build_reply) is what the app knows: template,
details received, what is still missing, numbered choices. Claude turns it into a natural answer to what the lawyer just said, with
the recent conversation in view, so it does not repeat the whole checklist every turn. When Claude is off or fails, the rule-built
reply stays. Nothing sent or received is logged.
"""
import uuid
from typing import Optional

from sqlalchemy.orm import Session

from app.core.claude_subscription import RunQuery
from app.petition.db.case_repository import CaseRepository
from app.petition.schemas.chat_schema import ChatMessageOut, SendMessageResponse
from app.petition.services import claude_writer

RUN_QUERY: Optional[RunQuery] = None  # tests put a fake Claude here
HISTORY_MESSAGES = 10
MAX_CHARS = 2000
SYSTEM = ("You are the petition-drafting assistant inside Lawyer AI, talking with an advocate in Tamil Nadu. Write your next chat "
          "reply. The app's current state is given as 'What the app knows'; it is accurate: never add a fact, field or option that is "
          "not in it. If it has a numbered list of choices, keep those numbers and options exactly, since the advocate answers with a "
          "number. Respond to what the advocate just said, mention only what is new or still needed (do not repeat every detail "
          "already received), and ask for the next few missing details in a natural way. Reply in the advocate's language (Tamil "
          "or English, as they wrote). Be short.")


def _history(repo: CaseRepository, chat_id: uuid.UUID, skip_id: int) -> str:
    messages = [m for m in repo.list_messages(chat_id) if m.id != skip_id][-HISTORY_MESSAGES:]
    return "\n\n".join(f"{'Advocate' if m.role == 'user' else 'Assistant'}: {m.content[:MAX_CHARS]}" for m in messages)


def naturalize(session: Session, user: str, chat_id: uuid.UUID, content: str, response: SendMessageResponse) -> SendMessageResponse:
    """The same response with Claude's wording of the reply, or unchanged when Claude is off or fails."""
    if RUN_QUERY is None and not claude_writer.enabled():
        return response
    with session.begin():
        history = _history(CaseRepository(session), chat_id, response.assistant_message.id)
    case = response.case
    state = (f"Template: {case.template.template_name if case.template else 'not chosen yet'}; can generate now: {case.can_generate}\n"
             f"{response.assistant_message.content}")
    prompt = f"Conversation so far:\n{history}\n\nWhat the app knows (rule-built reply):\n{state}\n\nThe advocate's latest message: {content}"
    text = claude_writer.ask_text(SYSTEM, prompt, run_query=RUN_QUERY)
    if not text:
        return response
    with session.begin():
        message = CaseRepository(session).set_message_content(response.assistant_message.id, text)
        out = ChatMessageOut(id=message.id, role=message.role, content=message.content, created_at=message.created_at)
    return SendMessageResponse(assistant_message=out, case=response.case)
