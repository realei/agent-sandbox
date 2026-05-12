"""
Tools the agent can call.

Every tool here is a thin wrapper that runs *inside the sandbox* via
sandbox.exec. The host never touches the filesystem directly — this is what
makes it a sandbox rather than a chatbot with shell access.

We expose four primitives. That's enough to read a skill, write code, and
execute it:
  - bash:        run a shell command
  - view:        read a file or list a directory
  - create_file: write a new file
  - str_replace: edit an existing file by unique string replacement
"""

from __future__ import annotations

import json
import shlex
from typing import Any

from sandbox import Sandbox


# ---------------------------------------------------------------------------
# Tool schemas — fed to the model in the Anthropic Messages API format.
# ---------------------------------------------------------------------------

TOOLS: list[dict[str, Any]] = [
    {
        "name": "bash",
        "description": (
            "Run a bash command inside the sandbox. Working directory is "
            "/workspace. Use this to execute scripts, run python, install "
            "packages, inspect files, etc."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "command": {"type": "string", "description": "Shell command to run"},
            },
            "required": ["command"],
        },
    },
    {
        "name": "view",
        "description": (
            "View a file's contents or list a directory. For text files, "
            "returns numbered lines. Use this before editing a file."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Absolute path inside the sandbox"},
            },
            "required": ["path"],
        },
    },
    {
        "name": "create_file",
        "description": "Create a new file with the given content. Overwrites if it exists.",
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "content": {"type": "string"},
            },
            "required": ["path", "content"],
        },
    },
    {
        "name": "str_replace",
        "description": (
            "Replace `old_str` with `new_str` in a file. `old_str` must appear "
            "exactly once in the file."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "old_str": {"type": "string"},
                "new_str": {"type": "string"},
            },
            "required": ["path", "old_str", "new_str"],
        },
    },
]


# ---------------------------------------------------------------------------
# Dispatch
# ---------------------------------------------------------------------------

# Trim very long tool output so we don't blow the context window. The agent
# can re-read with grep / head / tail if it needs more.
MAX_OUTPUT_CHARS = 8000


def _truncate(text: str) -> str:
    if len(text) <= MAX_OUTPUT_CHARS:
        return text
    head = text[: MAX_OUTPUT_CHARS // 2]
    tail = text[-MAX_OUTPUT_CHARS // 2 :]
    return f"{head}\n\n... [truncated {len(text) - MAX_OUTPUT_CHARS} chars] ...\n\n{tail}"


def run_tool(sandbox: Sandbox, name: str, args: dict[str, Any]) -> str:
    """Dispatch a tool call. Always returns a string for the model."""
    try:
        if name == "bash":
            rc, out, err = sandbox.exec(args["command"])
            body = ""
            if out:
                body += f"--- stdout ---\n{out}"
            if err:
                body += f"\n--- stderr ---\n{err}"
            body += f"\n--- exit code: {rc} ---"
            return _truncate(body)

        if name == "view":
            path = args["path"]
            # Detect directory vs file, then format accordingly.
            cmd = (
                f"if [ -d {shlex.quote(path)} ]; then "
                f"  echo '[directory listing]'; ls -la {shlex.quote(path)}; "
                f"elif [ -f {shlex.quote(path)} ]; then "
                f"  nl -ba {shlex.quote(path)}; "
                f"else echo 'NOT FOUND: {path}'; fi"
            )
            rc, out, err = sandbox.exec(cmd)
            return _truncate(out or err or "(empty)")

        if name == "create_file":
            path = args["path"]
            content = args["content"]
            # Pass the content via stdin to avoid shell-quoting headaches.
            # We use python here for safety vs. heredocs.
            payload = json.dumps({"path": path, "content": content})
            cmd = (
                "python3 -c \"import json,os,sys; "
                "d=json.loads(sys.stdin.read()); "
                "os.makedirs(os.path.dirname(d['path']) or '.', exist_ok=True); "
                "open(d['path'],'w').write(d['content']); "
                "print('wrote', d['path'], len(d['content']), 'bytes')\""
            )
            # Use docker exec with stdin
            rc, out, err = sandbox.exec(f"echo {shlex.quote(payload)} | {cmd}")
            return _truncate(out or err)

        if name == "str_replace":
            payload = json.dumps(args)
            script = (
                "import json,sys\n"
                "d=json.loads(sys.stdin.read())\n"
                "p=d['path']; old=d['old_str']; new=d['new_str']\n"
                "t=open(p).read()\n"
                "n=t.count(old)\n"
                "if n==0: print('ERROR: old_str not found'); sys.exit(1)\n"
                "if n>1: print(f'ERROR: old_str appears {n} times, must be unique'); sys.exit(1)\n"
                "open(p,'w').write(t.replace(old,new))\n"
                "print('replaced 1 occurrence in', p)\n"
            )
            cmd = f"echo {shlex.quote(payload)} | python3 -c {shlex.quote(script)}"
            rc, out, err = sandbox.exec(cmd)
            return _truncate(out or err)

        return f"ERROR: unknown tool {name}"

    except Exception as e:  # noqa: BLE001 — surface any error to the model
        return f"ERROR running {name}: {e}"
