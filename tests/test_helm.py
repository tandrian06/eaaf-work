import os
from pathlib import Path
import shutil
import subprocess

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
HELM = os.getenv("HELM_BIN") or shutil.which("helm")
pytestmark = pytest.mark.skipif(not HELM, reason="Helm is required for chart contract tests")


def render(*overrides, success=True):
    command = [HELM, "template", "work", str(ROOT / "charts/eaaf-work"),
               "--set", "image.repository=eaaf-work", "--set", "image.tag=review",
               "--set", "gateway.url=http://core-eaaf-core-gateway:8000"]
    for override in overrides:
        command.extend(["--set", override])
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if not success:
        assert result.returncode != 0
        return []
    assert result.returncode == 0, result.stderr
    return list(yaml.safe_load_all(result.stdout))


def test_work_remains_an_independent_client_without_application_keys():
    resources = render()
    pod = next(item for item in resources if item["kind"] == "Deployment")["spec"]["template"]
    assert pod["metadata"]["labels"]["eaaf.io/core-client"] == "true"
    assert pod["spec"]["automountServiceAccountToken"] is False
    container = pod["spec"]["containers"][0]
    assert {entry["name"] for entry in container["env"]} == {"EAAF_GATEWAY_URL", "PYTHONDONTWRITEBYTECODE"}
    assert container["readinessProbe"]["httpGet"]["path"] == "/readyz"
    assert container["livenessProbe"]["httpGet"]["path"] == "/healthz"
    assert container["securityContext"]["readOnlyRootFilesystem"] is True
    assert not any(item["kind"] == "Ingress" for item in resources)


def test_private_ca_and_tls_ingress_are_explicit():
    resources = render("gateway.caSecretName=core-ca", "ingress.enabled=true",
                       "ingress.className=example", "ingress.host=work.example.test",
                       "ingress.tlsSecretName=work-tls")
    ingress = next(item for item in resources if item["kind"] == "Ingress")
    assert ingress["spec"]["tls"][0]["secretName"] == "work-tls"
    pod = next(item for item in resources if item["kind"] == "Deployment")["spec"]["template"]["spec"]
    assert any(volume.get("secret", {}).get("secretName") == "core-ca" for volume in pod["volumes"])


@pytest.mark.parametrize("override", ["gateway.url=", "gateway.url=ftp://invalid", "replicaCount=0", "ingress.enabled=true"])
def test_incomplete_or_invalid_deployment_is_refused(override):
    render(override, success=False)
