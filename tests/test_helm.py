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


def test_oidc_uses_explicit_existing_secret_and_hides_callback_from_access_logs():
    resources = render('auth.enabled=true', 'auth.issuer=https://issuer.test', 'auth.clientId=client',
        'auth.publicUrl=https://work.test', 'auth.secretName=work-runtime', 'auth.databaseCaSecretName=rds-ca')
    pod = next(item for item in resources if item['kind'] == 'Deployment')['spec']['template']['spec']
    container = pod['containers'][0]
    assert '--no-access-log' in container['args']
    env = {entry['name']: entry for entry in container['env']}
    assert env['EAAF_AUTH_MODE']['value'] == 'oidc'
    assert env['EAAF_HR_API_KEY']['valueFrom']['secretKeyRef'] == {'name': 'work-runtime', 'key': 'EAAF_HR_API_KEY'}
    assert env['EAAF_WORK_DATABASE_URL']['valueFrom']['secretKeyRef']['name'] == 'work-runtime'
    assert not {'LITELLM_MASTER_KEY', 'OPENAI_API_KEY', 'ANTHROPIC_API_KEY'} & env.keys()
    assert any(v.get('secret', {}).get('secretName') == 'rds-ca' for v in pod['volumes'])
    render('auth.enabled=true', success=False)
