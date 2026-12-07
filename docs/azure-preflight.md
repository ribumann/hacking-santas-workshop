# Optional Module 0: deploy and preflight

**Purpose:** prepare a cloud sandbox you control, understand its [trust boundaries](architecture.md#optional-participant-cloud-isolation),
and discover permission/policy/network blockers before they consume workshop time.
This module is optional pre-work for Modules 4/5, not a prerequisite for Scenarios
1–3. The two-hour agenda and its 60-minute core remain unchanged. Full extensions
are self-paced afterward; the final 10 minutes (`110–120 min`) can instead replace the demo with
one preflighted HQ review or already-ingested KQL query, not both complete labs.
There is no extra mandatory session duration.

## Choose your route and environment

Use your own subscription, or an explicitly authorized **new dedicated resource
group per participant per extension** in a shared subscription. Same subscription
type/company policy is representative, not authorization. Get cost approval and
confirm allowed regions first. Use a random session suffix, not a person's name
or email. Never reuse another lab group. The scripts derive resource names from
subscription/group/session, so different groups can deploy concurrently even
with the same prefix. Do not peer these isolated VNets: HQ deliberately uses
the same private address range in each independent VNet.

The core remains private Codespaces-first with local fallback. Optional cloud
tooling additionally requires Azure CLI 2.79+, Bicep, PowerShell 7 (`pwsh`), Python
3.12 and uv. These Azure/PowerShell tools are **not promised by the core dev
container**. Install them in that Codespace using the official
[Azure CLI](https://learn.microsoft.com/cli/azure/install-azure-cli-linux),
[PowerShell](https://learn.microsoft.com/powershell/scripting/install/installing-powershell-on-linux)
and [Bicep](https://learn.microsoft.com/azure/azure-resource-manager/bicep/install)
instructions, subject to company policy, or use the core's cloud-capable local
fallback. Stop if installation is denied; do not bypass controls.

Run commands from the repository root. Deployment commands below use PowerShell
7 on Windows/Linux/macOS; `uv run ...` also works in a Codespace shell. Run HQ
**preview in the same machine/Codespace as your private app**, because its target
is loopback. Azure CLI on your laptop cannot replay into a Codespace's loopback.
Deployment may run elsewhere under your own identity, but repeat sign-in and
identity preflight wherever preview or SOC upload runs. Never copy CLI token
caches or another person's credentials. For SOC, select the database on the
machine that actually ran the core, not a newly created empty database.

```powershell
uv sync --locked
pwsh --version
az version
az bicep version
az extension show --name containerapp  # HQ only
```

If needed and authorized, `az bicep install` and
`az extension add --name containerapp` install client tooling, not Azure resources.
Use `python -m uv` in place of `uv` if installed uv is not on PATH. On managed
networks, use your approved proxy/certificate setup; never disable TLS checks.

## Identity and permission checkpoints

Sign in yourself, inspect available subscriptions and explicitly choose the
authorized one. Do not paste credentials, tokens or CLI output into prompts.

```powershell
az login
az account list -o table
$sub = '<approved-subscription-guid>'
az account set --subscription $sub
az account show --query '{subscription:id,name:name,tenant:tenantId,userType:user.type}' -o json
az ad signed-in-user show --query id -o tsv
$tenant = '<tenant-guid-from-your-selected-account>'
$principal = '<your-signed-in-user-object-guid>'
uv run python infra/identity.py --subscription $sub --tenant $tenant --principal $principal
if ($LASTEXITCODE -ne 0) { throw 'Identity preflight failed; stop' }
```

The scripts check AzureCloud, subscription, tenant and signed-in **user**, never
switch accounts, and recheck before writes. SDK/REST data tokens are also checked
for matching tenant/user. These checks detect mistakes, not grant permissions.
Being Contributor does not automatically grant role-assignment permission.

| Action | Required access and boundary |
|---|---|
| Prepare | Create a new group at the subscription; someone without that permission needs an authorized deployer, not a wider grant to themselves. |
| HQ deploy | Deploy only the HQ group's App, Network, Storage, Managed Identity and Registry resources, read inventory/grants, run ACR Tasks and assign Blob contributor at the plans container and AcrPull at the dedicated registry to the job identity. |
| HQ operate | Job update/start, execution/replica read and authenticated platform log access on the authorized HQ resources. This is powerful: job overrides can execute as its identity. No human Blob role is needed for relay preview. |
| SOC deploy | Deploy workspace/table/DCR in its group, read inventory/grants, assign Monitoring Metrics Publisher **at the DCR only** to the selected user. |
| SOC use | Read that DCR, ingest via its endpoint and query that workspace. If inherited access is insufficient, an authorized owner may grant Log Analytics Reader at that **workspace only**. The cleanup guard recognizes that exact selected-user reader grant. |
| Cleanup | Delete only your exact group, with inventory/grant reads and matching ownership markers. Unexpected resources/grants stop deletion for owner review. |

Never request subscription Owner as a shortcut. If you cannot deploy, an
authorized owner may use the deployment scripts with **their own** selected
identity and ownership markers, then explicitly authorize your operational
access on those dedicated resources. Record who pays, who can view synthetic
events/plans, who serializes a shared HQ job, and who cleans up. Do not pretend
the participant owns that deployment: its owner runs cleanup. For SOC, the
owner must arrange the participant's DCR publisher/query rights; additional
grants must be reviewed/removed by their owner before guarded cleanup.

Providers must already be registered (scripts only read registration state):
HQ uses Microsoft.App, Network, Storage, ContainerRegistry, ManagedIdentity,
Authorization and Resources; SOC uses OperationalInsights, Insights,
Authorization and Resources. Check a provider with:

```powershell
az provider show --subscription $sub --namespace Microsoft.App --query registrationState -o tsv
```

Request registration from the subscription owner if denied/missing. Scripts
cannot guarantee RBAC or capacity until ARM actually evaluates deployment.
Review explicit `AuthorizationFailed`, `RequestDisallowedByPolicy`, regional
capacity and data-plane 403 errors. Stop on a denial: retain the error code,
operation and resource scope (not tokens), ask the owner, and use local evidence
in the meantime. Never enable public Blob access or seek a policy exemption.
The company-managed policy profile previously disabled Storage public networking;
HQ uses a private endpoint deliberately. North Europe has worked for this
profile; West Europe previously lacked capacity. Neither observation guarantees
your allocation. Do not silently switch region or subscription.

## Allocate isolated targets

Keep these variables for deployment **and cleanup**, without secrets. For
independent later sessions record your own chosen values somewhere private.

```powershell
$session = [guid]::NewGuid().ToString('N').Substring(0,12)
$common = @{
  SubscriptionId = $sub
  TenantId = $tenant
  PrincipalId = $principal
  NamePrefix = 'santalab'
  Location = 'northeurope' # use your explicitly approved region
  SessionId = $session
}
$hq = $common.Clone()
$hq.ResourceGroupName = "rg-savechristmas-hq-$session"
$soc = $common.Clone()
$soc.ResourceGroupName = "rg-savechristmas-soc-$session"
```

Deploy only what you chose:

```powershell
# Module 4 only:
.\infra\hq\deploy.ps1 -Action Prepare @hq -Approve
.\infra\hq\deploy.ps1 -Action Preview @hq
# Read the what-if and costs before consenting:
.\infra\hq\deploy.ps1 -Action Deploy @hq -Approve

# Module 5 only:
.\infra\soc\deploy.ps1 -Action Prepare @soc -Approve
.\infra\soc\deploy.ps1 -Action Preview @soc
# Read the what-if and costs before consenting:
.\infra\soc\deploy.ps1 -Action Deploy @soc -Approve
```

`Prepare` creates only a tagged empty group, required by ARM group what-if.
`Preview` never writes. `Deploy -Approve` shows another what-if and then
**automatically proceeds**, including HQ image build/job deployment: approval
is not an interactive pause. Neither script starts a replay or uploads events.
They reject wrong ownership, unknown resources, unexpected in-scope grants and
unsafe what-if changes. SOC also pins the selected ingestion principal in the
group tags. Group creation is an upsert API: a check cannot eliminate a race
with someone intentionally creating the exact same group. Unique group names,
not shared simultaneous updates, are the concurrency boundary.

**Checkpoint:** note printed HQ storage/job names and SOC workspace/DCR names
and workspace customer ID. Inspect the deployed resources in Azure; HQ Blob
public networking must be Disabled with an approved private endpoint. Then
follow [Module 4](azure-grinch-hq.md) or [Module 5](azure-soc.md). If a write
times out, its remote outcome is unknown: inspect that exact group/deployment
before any retry. Partial deployments still cost money and need cleanup.

## What exists, costs and exit

HQ deploys a no-ingress job, managed identity, private Storage/Blob endpoint,
DNS/VNet and Basic ACR; it never deploys the vulnerable app. The image contains
only the planner and dependencies. SOC deploys a workspace, custom table and
direct DCR, not a security product or detection rule. The app remains loopback.
Logs/ingestion/query use authenticated Azure HTTPS endpoints, not anonymous
data access; those endpoints still need company-network reachability.

HQ costs can include private endpoint, DNS, registry/build, environment egress
infrastructure and job/storage usage even when not actively replaying. SOC
charges can include ingestion/retention; its 1 GB/day cap is **not a spending
limit**. Check current [Azure prices](https://azure.microsoft.com/pricing/)
and your approved resource-level budget before deploying. No Sentinel/Defender
paid plans, trials, subscription governance changes or secrets are required.

If blocked, finish Scenarios 1–3, compare their preserved local JSON, and review
the [layered control gates](security-learning.md#layered-agentic-control-gates)
and [cloud isolation model](architecture.md#optional-participant-cloud-isolation). An
authorized facilitator may demonstrate their own cloud resources; observation
is not equivalent to personally completing a cloud checkpoint.

Afterward delete the exact groups using each guide's guarded cleanup, then
check actual absence and possible managed-environment infrastructure leftovers.
If you retain resources for optional investigations, explicitly accept ongoing
costs and ownership and schedule your own cleanup; retention is not the default.
