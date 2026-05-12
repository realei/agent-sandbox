# Sandbox image for the agent.
# Includes Python, Node.js (for pptxgenjs), LibreOffice (for PDF conversion),
# and Poppler (for pdftoppm). The agent runs *inside* this container.
FROM python:3.11-slim

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# System deps required by the pptx skill
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl ca-certificates git \
    libreoffice \
    poppler-utils \
    fonts-dejavu \
    nodejs npm \
 && rm -rf /var/lib/apt/lists/*

# Python deps used by the skill's helper scripts
RUN pip install --no-cache-dir python-pptx Pillow lxml

# pptxgenjs is the JS library the skill uses for "create from scratch".
# Set NODE_PATH so `require("pptxgenjs")` from scripts outside the global
# modules tree (e.g. /workspace/foo.js) can resolve the package.
RUN npm install -g pptxgenjs@3.12.0
ENV NODE_PATH=/usr/local/lib/node_modules

# Convention: the agent works inside /workspace.
# /workspace/input  -> read-only inputs from host
# /workspace/output -> outputs written back to host
# /workspace/skills -> skills mounted read-only from host
WORKDIR /workspace
RUN mkdir -p /workspace/input /workspace/output /workspace/skills

# Keep the container alive so the host can `docker exec` into it
CMD ["sleep", "infinity"]
