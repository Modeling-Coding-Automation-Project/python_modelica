"""Exercise Dev Container GPU selection without requiring a GPU."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
# Use Git Bash on Windows, where bash.exe on PATH may launch WSL.
BASH = Path(os.environ["ProgramFiles"]) / \
    "Git/bin/bash.exe" if os.name == "nt" else "bash"

# Find Git Bash's Unix utilities even when launched from PowerShell. Keep Docker
# local to this shell so an installed docker.exe cannot run the probe.
MOCK_DOCKER = """
PATH="/usr/bin:$PATH"
docker() {
  case "$1" in
    info) return "${INFO_STATUS:-0}" ;;
    image) return "${IMAGE_STATUS:-0}" ;;
    pull) return "${PULL_STATUS:-0}" ;;
    run) echo "GPU probe result" >&2; return "${GPU_STATUS:-0}" ;;
    *) return 99 ;;
  esac
}
"""


class DevContainerGpuTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.config = root / ".devcontainer"
        self.config.mkdir()
        (root / "docker").mkdir()
        script = (ROOT / ".devcontainer/select-gpu.sh").read_text()
        (self.config / "select-gpu.sh").write_text(script, newline="\n")
        shutil.copy(ROOT / "docker/docker-compose.nvidia.yml", root / "docker")
        self.override = self.config / "docker-compose.generated.yml"

    def run_selector(self, **env):
        # Supply the script as $0 so its relative paths resolve as in a direct invocation.
        return subprocess.run(
            [BASH, "-c", MOCK_DOCKER + 'source "$0"',
                ".devcontainer/select-gpu.sh"],
            cwd=self.config.parent, env={**os.environ, **env}, text=True, capture_output=True,
        )

    def test_selects_gpu_and_falls_back_to_cpu_on_failed_probe(self):
        result = self.run_selector()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            self.override.read_text(),
            (ROOT / "docker/docker-compose.nvidia.yml").read_text(),
        )

        result = self.run_selector(GPU_STATUS="1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("GPU probe result", result.stderr)
        self.assertEqual(self.override.read_text(),
                         "services:\n  python_modelica_env: {}\n")

    def test_docker_or_image_failure_stops_without_selecting_cpu(self):
        for env in ({"INFO_STATUS": "1"}, {"IMAGE_STATUS": "1", "PULL_STATUS": "1"}):
            with self.subTest(env=env):
                result = self.run_selector(**env)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(self.override.exists())


if __name__ == "__main__":
    unittest.main()
