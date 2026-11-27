"""The chat working inside a folder on the user's own PC (the desktop app's "Project or folder").

The files are on the user's computer and this server cannot reach them. So Claude is given four tools (list_files, read_file, write_file,
edit_file) that only RELAY: each call is sent to the desktop app as a `tool_request` event; the app asks the user when the tool changes a
file, does the work in the chosen folder (the app enforces the folder, the file types and the backup), and posts the outcome back to
POST /api/chat/project-agent/{run}/tool-result. A denied or unanswered request comes back to Claude as a refusal it must accept.

Events go to the app as they happen: text (what Claude says along the way), tool_request, done (the final reply), error.
Nothing the user's files contain is logged here.
"""
import asyncio
import base64
import binascii
import hashlib
import os
import uuid
from typing import Any, AsyncIterator, Awaitable, Callable, Dict, List, Optional

from app.services import docx_edit, legal_sites, pdf_read
from app.core.claude_subscription import ClaudeCallError, final_result, subscription_options
from app.services.general_chat import transcript

TOOL_SERVER = "project"
TOOLS = ("list_files", "read_file", "write_file", "edit_file", "search_files", "find_on_computer")  # what Claude sees
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".tif", ".tiff")
# web_access is only a question to the user (may Claude search / open this?); the app does nothing else for it.
# What the desktop app is asked to do. The last three carry a Word file's bytes (base64): the server reads and edits the .docx, the app
# keeps the folder rules, the backup and the user's permission.
RELAYED = TOOLS + ("read_bytes", "edit_docx", "create_docx", "web_access")
MCP_TOOL_NAMES = tuple(f"mcp__{TOOL_SERVER}__{name}" for name in TOOLS)
ANSWER_TIMEOUT_S = 300.0   # how long the user has to answer a permission request before it counts as a refusal
RUN_TIMEOUT_S = 900.0
MAX_AGENT_TURNS = 25
MAX_RESULT_CHARS = 60000
MAX_BYTES_CHARS = 15_000_000   # a .docx or .pdf of up to 10 MB, as base64
WEB_TOOLS = ("WebSearch", "WebFetch")
SYSTEM = ("You are Claude, the assistant inside Lawyer AI, an app used by advocates in Tamil Nadu, India. The user's files are on their "
          "own computer ({folder}). You work on them with your tools: list_files, read_file, write_file and edit_file. Paths are always "
          "relative to that folder. Text files (.txt, .md, .csv, .json, .html, .xml) and Word files (.docx) can be read or changed; PDFs and pictures (.png, .jpg, .tif) can be read; search_files finds files by the words in them; for other files tell the "
          "user to attach them with the paperclip. In a .docx, edit_file changes one exact piece of text inside ONE paragraph (formatting is kept; "
          "make one edit per paragraph) and write_file can only create a NEW .docx from plain text (a line starting with '# ' is a heading), "
          "never replace an existing one. A .pdf can only be read (read_file, optionally with pages like \"2-5\" for a long file); a scanned page is read by OCR (a few pages per request; use pages for more), "
          "and OCR text can contain mistakes, so say so when you rely on it for names, numbers or dates. "
          "You can also search and read the web, but ONLY the legal websites you are allowed to use (courts, statutes, gazettes, Tamil Nadu government services, legal news) and ONLY for the legal work in this app: refuse any other web request, such as shopping, entertainment, news or general browsing. Each search or page needs the user's permission; keep client and party names out of "
          "search queries (they are confidential) and cite the pages you used. Look before you change: read a file before editing it, and prefer edit_file (a small exact "
          "change) over write_file (replaces the whole file). If the user does not know where a file is, or names a file that is not in the project, use find_on_computer with its name: the app asks the "
          "user, searches the whole computer and shows the matching files to the user, who confirms the right one. Then tell the user in plain words "
          "where it is (the full path from the result). Do not open or change a file the user has not confirmed. After a confirmation only that one "
          "file is open: use read_file / edit_file with its file name. Every change needs the user's permission in the app. If a tool result says the "
          "user denied it or did not answer, accept that: do not try the same change again, and tell the user plainly that nothing was changed. "
          "Never say you changed a file unless the tool result says it was changed. The files are confidential client material. Reply in the "
          "language the user writes in, briefly.")

Relay = Callable[[str, Dict[str, Any]], Awaitable[Dict[str, Any]]]
StreamQuery = Callable[[str, Any], AsyncIterator[Any]]


class Run:
    """One message being worked on: the events for the app, and the tool calls waiting for the user's answer."""

    def __init__(self, user: str) -> None:
        self.id = uuid.uuid4().hex
        self.user = user
        self.queue: "asyncio.Queue[Dict[str, Any]]" = asyncio.Queue()
        self.pending: Dict[str, "asyncio.Future[Dict[str, Any]]"] = {}
        self.kinds: Dict[str, str] = {}

    def emit(self, event: Dict[str, Any]) -> None:
        self.queue.put_nowait(event)

    async def call_tool(self, tool: str, args: Dict[str, Any]) -> Dict[str, Any]:
        """Asks the app to run `tool`; {ok, text}. A refusal, a timeout or a closed app all come back as ok=False."""
        problem = check_args(tool, args)
        if problem:
            return {"ok": False, "text": problem}
        request_id = uuid.uuid4().hex
        future: "asyncio.Future[Dict[str, Any]]" = asyncio.get_running_loop().create_future()
        self.pending[request_id] = future
        self.kinds[request_id] = tool
        self.emit({"type": "tool_request", "id": request_id, "tool": tool, "args": args})
        try:
            return await asyncio.wait_for(future, ANSWER_TIMEOUT_S)
        except asyncio.TimeoutError:
            return {"ok": False, "text": "The user did not answer in time, so nothing was done."}
        finally:
            self.pending.pop(request_id, None)
            self.kinds.pop(request_id, None)

    def answer(self, request_id: str, ok: bool, text: str) -> bool:
        future = self.pending.get(request_id)
        if future is None or future.done():
            return False
        text = str(text)
        if self.kinds.get(request_id) == "read_bytes":  # a file's bytes are never cut: too big means refused
            future.set_result({"ok": bool(ok), "text": text} if len(text) <= MAX_BYTES_CHARS else {"ok": False, "text": "The file is too large."})
        else:
            future.set_result({"ok": bool(ok), "text": text[:MAX_RESULT_CHARS]})
        return True

    def close(self) -> None:
        """The app went away: every waiting tool call becomes a refusal so the agent can end."""
        for future in list(self.pending.values()):
            if not future.done():
                future.set_result({"ok": False, "text": "The user closed the request, so nothing was done."})


def is_docx(args: Dict[str, Any]) -> bool:
    return isinstance(args.get("path"), str) and args["path"].lower().endswith(".docx")


def unreachable(message: str) -> Dict[str, Any]:
    return {"ok": False, "text": message}


async def read_docx(run: "Run", args: Dict[str, Any]) -> Dict[str, Any]:
    got = await run.call_tool("read_bytes", {"path": args.get("path", "")})
    if not got["ok"]:
        return got
    try:
        text = await asyncio.to_thread(docx_edit.read_text, base64.b64decode(got["text"], validate=True))
    except (docx_edit.DocxError, binascii.Error) as error:
        return unreachable(str(error) if isinstance(error, docx_edit.DocxError) else "The file could not be read.")
    if not text.strip():
        return {"ok": True, "text": "(the document has no text)"}
    return {"ok": True, "text": text[:MAX_RESULT_CHARS] + (" … (cut)" if len(text) > MAX_RESULT_CHARS else "")}


def progress_to_app(run: "Run") -> Callable[[str], None]:
    """A progress function that is safe to call from the worker thread OCR runs in: it posts a `progress` event to the app."""
    loop = asyncio.get_running_loop()
    return lambda message: loop.call_soon_threadsafe(run.emit, {"type": "progress", "text": message})


async def read_pdf(run: "Run", args: Dict[str, Any]) -> Dict[str, Any]:
    got = await run.call_tool("read_bytes", {"path": args.get("path", "")})
    if not got["ok"]:
        return got
    try:
        text = await asyncio.to_thread(pdf_read.read_text, base64.b64decode(got["text"], validate=True), args.get("pages"), MAX_RESULT_CHARS,
                                     pdf_read.engine_ocr, pdf_read.engine_garbled, progress_to_app(run))
    except (pdf_read.PdfError, binascii.Error) as error:
        return unreachable(str(error) if isinstance(error, pdf_read.PdfError) else "The file could not be read.")
    return {"ok": True, "text": text}


def picture_text(data: bytes, progress: Callable[[str], None]) -> str:
    """A photo or scan read by OCR: made into a one-page-per-frame PDF first, then read like a scanned PDF."""
    from app.petition.builder.convert import image_to_pdf

    text = pdf_read.read_text(image_to_pdf(data), None, MAX_RESULT_CHARS, pdf_read.engine_ocr, pdf_read.engine_garbled, progress)
    first, _, rest = text.partition("\n")
    return f"(Picture, read by OCR)\n{rest}" if first.startswith("(PDF,") and rest else text


async def read_image(run: "Run", args: Dict[str, Any]) -> Dict[str, Any]:
    got = await run.call_tool("read_bytes", {"path": args.get("path", "")})
    if not got["ok"]:
        return got
    try:
        text = await asyncio.to_thread(picture_text, base64.b64decode(got["text"], validate=True), progress_to_app(run))
    except binascii.Error:
        return unreachable("The file could not be read.")
    except Exception as error:  # noqa: BLE001 - a damaged picture: the converter's own message is safe, anything else is generic
        return unreachable(str(error) if type(error).__name__ == "UnsupportedFile" else "The picture could not be read.")
    return {"ok": True, "text": text}


async def edit_docx(run: "Run", args: Dict[str, Any]) -> Dict[str, Any]:
    """Reads the file through the app, changes one piece of text, and asks the app to save it (the user is asked there)."""
    old, new = args.get("old_string"), args.get("new_string")
    if not isinstance(old, str) or not isinstance(new, str) or not old:
        return unreachable("old_string and new_string are needed.")
    got = await run.call_tool("read_bytes", {"path": args.get("path", "")})
    if not got["ok"]:
        return got
    try:
        original = base64.b64decode(got["text"], validate=True)
        changed = await asyncio.to_thread(docx_edit.replace_once, original, old, new)
    except (docx_edit.DocxError, binascii.Error) as error:
        return unreachable(str(error) if isinstance(error, docx_edit.DocxError) else "The file could not be read.")
    return await run.call_tool("edit_docx", {"path": args["path"], "old_string": old, "new_string": new,
                                              "data": base64.b64encode(changed).decode(), "base_hash": hashlib.sha256(original).hexdigest()})


async def create_docx(run: "Run", args: Dict[str, Any]) -> Dict[str, Any]:
    content = args.get("content")
    if not isinstance(content, str):
        return unreachable("content is needed.")
    data = await asyncio.to_thread(docx_edit.new_document, content)
    return await run.call_tool("create_docx", {"path": args["path"], "content": content, "data": base64.b64encode(data).decode()})


async def dispatch(run: "Run", tool: str, args: Dict[str, Any]) -> Dict[str, Any]:
    """What Claude's tool call turns into: a plain relay for text files, a server-side step for Word files."""
    problem = check_args(tool, args)
    if problem:
        return unreachable(problem)
    if isinstance(args.get("path"), str) and args["path"].lower().endswith(".pdf"):
        if tool == "read_file":
            return await read_pdf(run, args)
        if tool in ("write_file", "edit_file"):
            return unreachable("A PDF can only be read, not changed or created here.")
    if isinstance(args.get("path"), str) and args["path"].lower().endswith(IMAGE_EXT):
        if tool == "read_file":
            return await read_image(run, args)
        if tool in ("write_file", "edit_file"):
            return unreachable("A picture can only be read (by OCR), not changed or created here.")
    if is_docx(args):
        handler = {"read_file": read_docx, "edit_file": edit_docx, "write_file": create_docx}.get(tool)
        if handler:
            return await handler(run, args)
    return await run.call_tool(tool, args)


def check_args(tool: str, args: Dict[str, Any]) -> Optional[str]:
    """Early refusal of obviously wrong calls (the app checks again): unknown tool, odd path, wrong field types."""
    if tool not in RELAYED or not isinstance(args, dict):
        return "Unknown tool."
    path = args.get("path", "")
    if not isinstance(path, str) or len(path) > 500 or "\x00" in path:
        return "The path is not valid."
    if any(isinstance(args.get(f), str) and len(args[f]) > 2000 for f in ("pages", "kind", "query", "url")):
        return "That value is too long."
    if os.path.isabs(path) or path[:1] in ("/", "\\") or ".." in path.replace("\\", "/").split("/"):
        return "Use a path relative to the project folder, without '..'."
    for field in ("content", "old_string", "new_string", "data", "base_hash", "pages", "kind", "query", "url"):
        if field in args and not isinstance(args[field], str):
            return f"{field} must be text."
    return None


def build_tool_server(run: Run) -> Any:
    """The SDK tool server whose four tools forward to `run.call_tool`."""
    from claude_agent_sdk import create_sdk_mcp_server, tool

    def forward(name: str):
        async def handler(args: Dict[str, Any]) -> Dict[str, Any]:
            result = await dispatch(run, name, dict(args or {}))
            return {"content": [{"type": "text", "text": result["text"]}], "is_error": not result["ok"]}
        return handler

    text = {"type": "string"}
    schemas = {
        "list_files": ("List the files and folders in a folder of the project. path is relative to the project folder; empty means the top.",
                       {"path": text}, []),
        "read_file": ("Read a text, Word (.docx), PDF or picture (.png .jpg .tif, read by OCR) file of the project. For a long PDF, pages (like 2-5) reads only those pages.",
                      {"path": text, "pages": text}, ["path"]),
        "search_files": ("Find which files mention some words. Searches file names and the text inside text and Word files (not inside PDFs or pictures: "
                         "read those with read_file). path limits the search to a sub-folder; empty means the whole project.", {"query": text, "path": text}, ["query"]),
        "find_on_computer": ("Find a file by name anywhere on the user's computer (Downloads, Desktop, Documents, every drive) when they do not know where "
                             "it is. The user is asked first, then shown the matching files and chooses the right one; the result says which file they "
                             "confirmed. Searches file NAMES only.", {"query": text}, ["query"]),
        "write_file": ("Create a text file, or replace it completely. The user is asked first.", {"path": text, "content": text}, ["path", "content"]),
        "edit_file": ("Replace one exact piece of text in a file with new text. old_string must match exactly once. The user is asked first.",
                      {"path": text, "old_string": text, "new_string": text}, ["path", "old_string", "new_string"]),
    }
    tools = [tool(name, description, {"type": "object", "properties": properties, "required": required})(forward(name))
             for name, (description, properties, required) in schemas.items()]
    return create_sdk_mcp_server(TOOL_SERVER, tools=tools)


def web_gate(run: "Run") -> Dict[str, Any]:
    """Hooks that make Claude ask the user before every WebSearch / WebFetch: the app shows the exact query or address.
    A hook that fails blocks the call (on_failure="block"), so the web is never reached without an answer."""
    from claude_agent_sdk import HookMatcher

    async def ask_first(input_data: Dict[str, Any], _tool_use_id: Optional[str], _context: Any) -> Dict[str, Any]:
        tool_input = input_data.get("tool_input") or {}
        search = input_data.get("tool_name") == "WebSearch"
        sites = legal_sites.allowed_sites()

        def verdict(decision: str, reason: str, **extra: Any) -> Dict[str, Any]:
            return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": decision, "permissionDecisionReason": reason, **extra}}

        url = str(tool_input.get("url", ""))
        if not search and not legal_sites.url_allowed(url, sites):  # not a legal site: refused without even asking the user
            return verdict("deny", "Only legal websites can be opened here (" + ", ".join(sites) + "). Do not try another site; say it is not available.")
        args = {"kind": "search" if search else "fetch", "query" if search else "url": str(tool_input.get("query" if search else "url", ""))[:2000]}
        answer = await run.call_tool("web_access", args)
        if not answer["ok"]:
            return verdict("deny", answer["text"] or "The user did not allow web access.")
        if search:  # the search itself is limited to the legal sites, whatever Claude asked for
            return verdict("allow", "The user allowed it.", updatedInput={**tool_input, "allowed_domains": list(sites)})
        return verdict("allow", "The user allowed it.")

    return {"PreToolUse": [HookMatcher(matcher="|".join(WEB_TOOLS), hooks=[ask_first], timeout=ANSWER_TIMEOUT_S + 30, on_failure="block")]}


async def sdk_stream(prompt: str, options: Any) -> AsyncIterator[Any]:
    from claude_agent_sdk import query

    async for message in query(prompt=prompt, options=options):
        yield message


def spoken_text(message: Any) -> str:
    """The words Claude says in one assistant message (not tool calls)."""
    content = getattr(message, "content", None)
    if not isinstance(content, list):
        return ""
    return "".join(str(getattr(block, "text", "")) for block in content if hasattr(block, "text") and not hasattr(block, "name")).strip()


def failure_message(error: Exception) -> str:
    code = error.code if isinstance(error, ClaudeCallError) else ""
    if code == "claude_credentials":
        return "Claude is not connected. Check CLAUDE_CODE_OAUTH_TOKEN on the server."
    if isinstance(error, (asyncio.TimeoutError, TimeoutError)):
        return "Claude took too long to finish."
    return f"Claude did not answer ({code or type(error).__name__})"


async def drive(run: Run, message: str, history: List[Dict[str, str]], folder_name: str, model: str,
                stream_query: Optional[StreamQuery] = None) -> None:
    """Runs Claude on the message and reports through run.emit; always ends with a `done` or an `error` event."""
    system = SYSTEM.format(folder=folder_name[:160] if folder_name else "no folder is chosen yet, so only find_on_computer works until a file is confirmed")
    options = subscription_options(model, system, os.environ.get("PETITION_CLAUDE_EFFORT") or "medium", max_turns=MAX_AGENT_TURNS, tools=WEB_TOOLS,
                                   mcp_servers={TOOL_SERVER: build_tool_server(run)}, mcp_tools=MCP_TOOL_NAMES, hooks=web_gate(run))
    received: List[Any] = []

    async def consume() -> None:
        async for item in (stream_query or sdk_stream)(transcript(history, message, None), options):
            received.append(item)
            words = spoken_text(item)
            if words and not hasattr(item, "is_error"):
                run.emit({"type": "text", "text": words})

    try:
        await asyncio.wait_for(consume(), RUN_TIMEOUT_S)
        result = final_result(received)
        reply = result.result if isinstance(result.result, str) else ""
        run.emit({"type": "done", "reply": reply.strip() or "Done."})
    except asyncio.CancelledError:
        raise
    except Exception as error:  # noqa: BLE001 - only a safe description goes to the app
        run.emit({"type": "error", "message": failure_message(error)})
