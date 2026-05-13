# Agent Sandbox — Minimal Python Reference Implementation

A teaching-grade implementation of an agent sandbox: a host-side Python loop
that drives Claude through a tool-use loop, while every tool call is executed
inside an isolated Docker container with mounted I/O directories.

## Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│ HOST (your machine)                                             │
│                                                                 │
│  agent.py ── messages.create() ──► Anthropic API                │
│     │                                       │                   │
│     │       ◄── tool_use blocks ────────────┘                   │
│     ▼                                                           │
│  tools.py: run_tool(name, args)                                 │
│     │                                                           │
│     ▼                                                           │
│  sandbox.py: docker exec bash -lc "..."                         │
│     │                                                           │
│     ▼                                                           │
│ ┌──────────────────────────────────────────────────────────┐    │
│ │ DOCKER CONTAINER (network: none, mem: 2g, cpus: 2)       │    │
│ │                                                          │    │
│ │   /workspace/input    (host:workspace/input,  ro)        │    │
│ │   /workspace/output   (host:workspace/output, rw)        │    │
│ │   /workspace/skills   (host:workspace/skills, ro)        │    │
│ │                                                          │    │
│ │   Python 3.11 + Node.js + LibreOffice + Poppler          │    │
│ │   python-pptx, Pillow, pptxgenjs                         │    │
│ └──────────────────────────────────────────────────────────┘    │
└─────────────────────────────────────────────────────────────────┘
```

The host process **never** runs untrusted commands or touches files based on
model output. Everything goes through `docker exec`. That's what makes this a
sandbox rather than a chatbot with shell access.

## Files

```
agent-sandbox/
├── README.md
├── .env.example            # template for ANTHROPIC_API_KEY + LANGFUSE_*
├── setup.sh                # one-shot setup: workspace dirs + pptx skill
├── sandbox/
│   └── Dockerfile          # container image definition
└── host/
    ├── requirements.txt    # anthropic, python-dotenv, langfuse
    ├── sandbox.py          # docker lifecycle + exec wrapper
    ├── tools.py            # bash / view / create_file / str_replace
    └── agent.py            # the agent loop itself (with Langfuse tracing)
```

## Setup

```bash
# 1. create and activate a virtual environment
python3 -m venv .venv
source .venv/bin/activate

# 2. install host dependencies
pip install -r host/requirements.txt

# 3. build the sandbox image (one-time, ~5 min the first time)
docker build -t agent-sandbox:latest sandbox/

# 4. download the pptx skill and create workspace dirs
bash setup.sh

# 5. set your API keys
cp .env.example .env
# then edit .env and fill in:
#   ANTHROPIC_API_KEY            (required)
#   LANGFUSE_PUBLIC_KEY/SECRET   (optional, for tracing)
#   LANGFUSE_HOST                (optional, defaults to cloud.langfuse.com)
```

> Re-activate the venv in every new shell: `source .venv/bin/activate`

## Run

Make sure Docker Desktop is running, then:

```bash
python host/agent.py "Create a 5-slide presentation introducing Anthropic, \
themed around AI safety. Save it as /workspace/output/anthropic.pptx"
```

You'll see each turn of the loop printed: the assistant's text, every tool
call, and a snippet of each result. When the loop terminates, the deliverable
will be in `workspace/output/`.

## Optional: Langfuse tracing

If `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY` are set in `.env`, every run
is recorded on the Langfuse dashboard — full conversation per turn, token
usage per LLM call, and tool inputs/outputs. Without the keys, the SDK is a
no-op and the agent runs normally.

Sign up at https://cloud.langfuse.com (free tier works) or self-host from
https://langfuse.com/self-hosting.

## Things to try next

- **Add more tools.** A `web_fetch` tool, a `glob` tool, etc. Each one is a
  small addition to `tools.py` + an entry in `TOOLS`.
- **Add more skills.** Drop any skill folder into `workspace/skills/` and the
  agent will discover it automatically — the system prompt tells it to look
  there first.
- **Persist conversations.** Right now each run is fresh. Save `messages` to
  disk and reload it to get multi-session agents.
- **Swap the isolation layer.** The host code only depends on `Sandbox.exec`
  returning `(rc, stdout, stderr)`. Replace Docker with Firecracker, gVisor,
  or a remote VM and nothing else changes.

## Security notes

- The container runs with `--network none` by default. Drop this if your tasks
  need outbound calls, but be aware that the model now has internet access
  from inside the sandbox.
- `input/` is mounted read-only, so the agent can't corrupt user inputs.
- `output/` is the only writable host path. Everything else is ephemeral and
  vanishes with the container.
- This is a learning sandbox — production deployments need more (seccomp
  profiles, user namespaces, output size limits, per-task containers, etc.).
