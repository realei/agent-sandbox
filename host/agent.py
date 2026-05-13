"""
A minimal agent that runs in a loop:

  1. send messages + tool definitions to Claude
  2. if Claude returns tool_use blocks, run them in the sandbox
  3. send the tool results back as a user message
  4. repeat until Claude stops calling tools (end_turn)

That's the entire pattern. Everything else — skills, MCP, multi-agent
orchestration — is built on top of this loop.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import anthropic
from dotenv import load_dotenv
from langfuse import get_client, observe

from sandbox import Sandbox
from tools import TOOLS, run_tool

load_dotenv()  # pulls ANTHROPIC_API_KEY + LANGFUSE_* from .env at repo root

langfuse = get_client()


MODEL = "claude-sonnet-4-5"  # change to the model you have access to
MAX_TURNS = 30


SYSTEM_PROMPT = """\
You are an agent running inside a Linux sandbox. You have these tools: bash, \
view, create_file, str_replace. Your working directory is /workspace.

Filesystem layout:
  /workspace/input   — user-provided inputs (read-only)
  /workspace/output  — write your final deliverables here
  /workspace/skills  — reusable skills you should consult before working

WORKFLOW
1. Before doing anything else, list /workspace/skills and read any SKILL.md \
that looks relevant. Skills encode hard-won best practices — follow them.
2. Skills may reference additional files (editing.md, pptxgenjs.md, scripts/). \
Read them when the SKILL.md tells you to.
3. Do your work step by step. Run commands, inspect output, fix problems.
4. Place final deliverables in /workspace/output so they reach the user.

Be concise between tool calls — work, don't narrate.\
"""


@observe(as_type="generation", name="anthropic.messages.create")
def call_claude(client: anthropic.Anthropic, messages: list[dict]):
    response = client.messages.create(
        model=MODEL,
        max_tokens=4096,
        system=SYSTEM_PROMPT,
        tools=TOOLS,
        messages=messages,
    )
    langfuse.update_current_generation(
        model=MODEL,
        input=messages,
        output=[block.model_dump() for block in response.content],
        usage_details={
            "input": response.usage.input_tokens,
            "output": response.usage.output_tokens,
        },
        metadata={"stop_reason": response.stop_reason},
    )
    return response


@observe(name="tool_call")
def traced_run_tool(sandbox: Sandbox, name: str, args: dict) -> str:
    result = run_tool(sandbox, name, args)
    langfuse.update_current_span(
        input={"tool": name, "args": args},
        output=result,
    )
    return result


@observe()
def run_agent(user_task: str, host_root: Path) -> None:
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        sys.exit("ANTHROPIC_API_KEY not set")

    client = anthropic.Anthropic(api_key=api_key)
    messages: list[dict] = [{"role": "user", "content": user_task}]

    try:
        with Sandbox(host_root) as sandbox:
            for turn in range(1, MAX_TURNS + 1):
                print(f"\n========== turn {turn} ==========")
                response = call_claude(client, messages)

                # Echo any text the model produced
                for block in response.content:
                    if block.type == "text" and block.text.strip():
                        print(f"[assistant] {block.text}")

                # If no tool calls, we're done
                if response.stop_reason != "tool_use":
                    print(f"\n[agent] done (stop_reason={response.stop_reason})")
                    break

                # Append assistant turn verbatim (required by the API)
                messages.append({"role": "assistant", "content": response.content})

                # Execute every tool_use block, collect results
                tool_results = []
                for block in response.content:
                    if block.type != "tool_use":
                        continue
                    print(f"[tool] {block.name}({_preview(block.input)})")
                    result = traced_run_tool(sandbox, block.name, block.input)
                    print(f"[tool] -> {result[:200]}{'...' if len(result) > 200 else ''}")
                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": result,
                    })

                messages.append({"role": "user", "content": tool_results})
            else:
                print(f"\n[agent] hit MAX_TURNS={MAX_TURNS}, stopping")
    finally:
        langfuse.flush()


def _preview(d: dict) -> str:
    """One-line preview of tool args for the log."""
    s = ", ".join(f"{k}={str(v)[:60]!r}" for k, v in d.items())
    return s[:200]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("task", help="What you want the agent to do")
    parser.add_argument(
        "--root",
        default=str(Path(__file__).resolve().parent.parent / "workspace"),
        help="Host directory containing input/, output/, skills/",
    )
    args = parser.parse_args()
    run_agent(args.task, Path(args.root))


if __name__ == "__main__":
    main()
