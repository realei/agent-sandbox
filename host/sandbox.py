"""
Sandbox manager.

Owns the lifecycle of one Docker container that the agent uses as its
execution environment. The host process never runs untrusted code or
filesystem operations directly — everything is routed through `exec_in_sandbox`,
which shells out to `docker exec`.

Three host paths are bind-mounted into the container:
  - input/  -> /workspace/input    (read-only)
  - output/ -> /workspace/output   (read-write, this is where deliverables land)
  - skills/ -> /workspace/skills   (read-only)
"""

from __future__ import annotations

import subprocess
import uuid
from pathlib import Path


IMAGE_NAME = "agent-sandbox:latest"


class Sandbox:
    def __init__(self, host_root: Path):
        self.host_root = host_root.resolve()
        self.container_name = f"agent-sbx-{uuid.uuid4().hex[:8]}"
        self._started = False

    # ---------- image / container lifecycle ----------

    @staticmethod
    def build_image(dockerfile_dir: Path) -> None:
        """Build the sandbox image. Idempotent — Docker will use its cache."""
        print(f"[sandbox] building image {IMAGE_NAME} ...")
        subprocess.run(
            ["docker", "build", "-t", IMAGE_NAME, str(dockerfile_dir)],
            check=True,
        )

    def start(self) -> None:
        """Start the container with input/output/skills mounted."""
        input_dir = self.host_root / "input"
        output_dir = self.host_root / "output"
        skills_dir = self.host_root / "skills"
        for d in (input_dir, output_dir, skills_dir):
            d.mkdir(parents=True, exist_ok=True)

        cmd = [
            "docker", "run", "-d",
            "--name", self.container_name,
            "--rm",
            # No network by default — agents should be air-gapped unless you
            # explicitly need outbound calls. Drop this flag if you do.
            "--network", "none",
            # Resource limits — sensible defaults for a learning sandbox.
            "--memory", "2g",
            "--cpus", "2",
            # Mounts
            "-v", f"{input_dir}:/workspace/input:ro",
            "-v", f"{output_dir}:/workspace/output:rw",
            "-v", f"{skills_dir}:/workspace/skills:ro",
            IMAGE_NAME,
        ]
        subprocess.run(cmd, check=True, capture_output=True)
        self._started = True
        print(f"[sandbox] started container {self.container_name}")

    def stop(self) -> None:
        if not self._started:
            return
        subprocess.run(
            ["docker", "kill", self.container_name],
            capture_output=True,
        )
        self._started = False
        print(f"[sandbox] stopped container {self.container_name}")

    # ---------- command execution ----------

    def exec(self, command: str, timeout: int = 120) -> tuple[int, str, str]:
        """
        Run a shell command inside the container.
        Returns (returncode, stdout, stderr).
        """
        if not self._started:
            raise RuntimeError("Sandbox not started")

        proc = subprocess.run(
            ["docker", "exec", "-w", "/workspace", self.container_name,
             "bash", "-lc", command],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        return proc.returncode, proc.stdout, proc.stderr

    # ---------- context manager sugar ----------

    def __enter__(self) -> "Sandbox":
        self.start()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.stop()
