from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


class NativeDeployConfigTest(unittest.TestCase):
    def test_service_uses_single_worker_and_loopback(self):
        unit = (ROOT / "deploy" / "media-parser.service").read_text(encoding="utf-8")
        self.assertIn("User=media-parser", unit)
        self.assertIn("--workers 1", unit)
        self.assertIn("--worker-class sync", unit)
        self.assertIn("--bind 127.0.0.1:8051", unit)
        self.assertIn("ReadWritePaths=/opt/media-parser/data /opt/media-parser/logs", unit)
        self.assertIn("NoNewPrivileges=true", unit)

    def test_deployment_script_is_non_docker_and_preserves_existing_unit(self):
        script = (ROOT / "scripts" / "deploy-native.sh").read_text(encoding="utf-8")
        self.assertIn('[[ "$ROOT_DIR" == "/opt/media-parser" ]]', script)
        self.assertIn("uv python install 3.11", script)
        self.assertIn("--only-binary=:all:", script)
        self.assertIn('if [[ ! -f "$SERVICE_FILE" ]]; then', script)
        self.assertIn("不覆盖用户修改", script)
        self.assertNotIn("docker compose", script)
        self.assertNotIn("apt-get", script)

    def test_documentation_matches_service_path_and_port(self):
        doc = (ROOT / "docs" / "native-deployment.md").read_text(encoding="utf-8")
        self.assertIn("/opt/media-parser", doc)
        self.assertIn("127.0.0.1:8051", doc)
        self.assertIn("不会自动配置 Cloudflare Tunnel", doc)


if __name__ == "__main__":
    unittest.main()
