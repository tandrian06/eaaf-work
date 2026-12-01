# Deploy Work independently with Helm

`charts/eaaf-work` runs the browser client and department RAG separately from
Core. It consumes a reachable Core API; it never creates Core, PostgreSQL,
application keys or cloud infrastructure.

## Install

Build and publish a reviewed Work image from this repository's Dockerfile,
or load it into a disposable local cluster. Provide an immutable tag or digest:

```sh
helm upgrade --install work charts/eaaf-work --namespace eaaf \
  --set image.repository=YOUR_REGISTRY/eaaf-work --set image.tag=REVIEWED_SHA \
  --set gateway.url=http://core-eaaf-core-gateway:8000 --wait --timeout 5m
```

The example URL is the default Core chart Service in the same namespace.
For another namespace, supply its full Service DNS name. See the
[Core deployment guide](https://github.com/tandrian06/eaaf/blob/main/docs/helm-deployment.md)
for the database, provider routing and application-key setup.

Users enter their application key in the browser as before. Work relays it to
Core; the Work Deployment has no stored application/provider keys or database URL.
The included department corpus is versioned in the image. Keyword retrieval
is local; optional semantic retrieval still requires Core authorization and
the configured embedding provider. Each Work replica has its own in-memory
semantic cache, so cache rebuilds can result in additional embedding requests.
Browser conversation history remains client-side.

## Availability and access

- `/healthz` reports the Work process. `/readyz` checks Core's `/readyz` with a
  bounded request and returns 503 when Core or its ledger is unavailable.
  Use a Core version that supplies this endpoint; the older VM demo revision
  may need a separately reviewed upgrade before using the readiness contract.
- The Service is ClusterIP. No public ingress is created by default. Pods carry
  `eaaf.io/core-client=true`, matching the Core chart's same-namespace ingress
  NetworkPolicy. For cross-namespace clients, configure Core's trusted namespace
  selector and the cluster's network policy enforcement.
- For a privately signed Core TLS certificate, set `gateway.url` to its HTTPS
  DNS name and `gateway.caSecretName` to an existing Secret containing `ca.crt`.
  Hostname and CA verification stay enabled. Increment `secretRevision` when
  updating that Secret to roll out new Pods.
- To expose Work, supply an installed ingress controller and enable `ingress`
  with `className`, `host` and `tlsSecretName`. The chart requires these fields
  and references an existing TLS Secret; it does not obtain a certificate or
  choose cloud-specific controller annotations on your behalf.
- Pods are non-root, have a read-only root filesystem and bounded temporary
  storage, and receive no Kubernetes API token. Resources and replica count are
  configurable. A disruption budget keeps one Pod available during voluntary
  disruptions; with one replica it can block a node drain. Use suitable replica
  counts and capacity before production operations.

The chart's rollout strategy uses zero unavailable Pods and one surge Pod.
Readiness is a dependency check, not an end-to-end provider health test.
Ingress authentication, TLS termination, identity integration, outbound network
filtering and cloud secret synchronization require the surrounding platform.

## Local validation

The [Core local rehearsal](https://github.com/tandrian06/eaaf/blob/main/docs/helm-deployment.md#local-disposable-rehearsal)
builds both repositories, installs two separate releases and checks Work RAG,
two Gateway replicas, shared accounting and Gateway Pod replacement. It uses
only fresh test keys and the mock provider. Delete the dedicated Kind cluster
after testing. The existing AWS VMs and Docker Compose demo remain unchanged.

CI lints the chart, checks the rendered deployment/security/CA/ingress contracts
and runs the Work application tests. These checks do not replace multi-node,
load, ingress or cloud-specific acceptance tests.
