"""Offline tests of the isolated HQ template and deployment safety guards."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
TEMPLATE = ROOT / "infra" / "hq" / "main.bicep"
SCRIPT = ROOT / "infra" / "hq" / "deploy.ps1"
SUB = "11111111-1111-4111-8111-111111111111"
TENANT = "22222222-2222-4222-8222-222222222222"
PRINCIPAL = "33333333-3333-4333-8333-333333333333"
GROUP = "rg-savechristmas-private-test1234"
SESSION = "test1234"

# This test double is a local executable. It never invokes the real Azure CLI.
FAKE_AZ = r'''
import hashlib, json, os, pathlib, sys
args = sys.argv[1:]
state = pathlib.Path(os.environ["FAKE_AZ_DIR"])
case = os.environ.get("FAKE_AZ_CASE", "normal")
sub = os.environ["FAKE_SUB"]
group = os.environ["FAKE_GROUP"]
session = os.environ["FAKE_SESSION"]
suffix = hashlib.sha256(f"{sub}/{group.lower()}/{session}".encode()).hexdigest()[:8]
base = f"/subscriptions/{sub}/resourceGroups/{group}/providers"
identity_id = f"{base}/Microsoft.ManagedIdentity/userAssignedIdentities/santahq-id-{suffix}"
endpoint_id = f"{base}/Microsoft.Network/privateEndpoints/santahq-blob-{suffix}"
nic_id = f"{base}/Microsoft.Network/networkInterfaces/managed-nic"
owned_principal = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
tags = {"purpose": "operation-save-christmas-grinch-hq", "session": session}
with (state / "calls.jsonl").open("a", encoding="utf-8") as f:
    f.write(json.dumps(args) + "\n")
def out(value):
    print(json.dumps(value))
if args[:2] == ["cloud", "show"]:
    out({"name": "AzureCloud"})
elif args[:2] == ["account", "show"]:
    out({"id": "00000000-0000-0000-0000-000000000000" if case == "identity" else os.environ["FAKE_SUB"],
         "tenantId": os.environ["FAKE_TENANT"], "user": {"type": "user"}})
elif args[:3] == ["ad", "signed-in-user", "show"]:
    out({"id": os.environ["FAKE_PRINCIPAL"]})
elif args[:2] == ["provider", "show"]:
    out({"registrationState": "NotRegistered" if case == "provider" else "Registered"})
elif args[:2] == ["group", "exists"]:
    counter = state / "group-checks"
    count = int(counter.read_text()) + 1 if counter.exists() else 1
    counter.write_text(str(count))
    out(False if (state / "deleted").exists() else
        ((state / "prepared").exists() or
         (count > 1 if case == "race" else case != "new")))
elif args[:2] == ["group", "show"]:
    out({"location": "northeurope", "tags": {
        "purpose": "not-ours" if case == "tags" else "operation-save-christmas-grinch-hq",
        "session": session, "namePrefix": "santahq"}})
elif args[:2] == ["resource", "list"]:
    if case in ("owned", "external-nic"):
        out([{"id": identity_id, "tags": tags}, {"id": endpoint_id, "tags": tags}, {"id": nic_id}])
    else:
        out([{"id": base + "/Microsoft.Compute/virtualMachines/unrelated"}] if case == "resource" else [])
elif args[:3] == ["network", "private-endpoint", "show"]:
    out({"networkInterfaces": [{"id": nic_id if case == "owned" else "/subscriptions/other/nic"}]})
elif args[:2] == ["identity", "show"]:
    out({"principalId": owned_principal})
elif args[:1] == ["rest"]:
    roles = [{"id": "unexpected", "properties": {
        "scope": "/subscriptions/" + os.environ["FAKE_SUB"] +
        "/resourceGroups/" + os.environ["FAKE_GROUP"],
        "roleDefinitionId": "/providers/Microsoft.Authorization/roleDefinitions/other",
        "principalId": os.environ["FAKE_PRINCIPAL"]}}] if case == "role" else []
    if case == "owned":
        roles = [
            {"id": "blob", "properties": {
                "scope": f"{base}/Microsoft.Storage/storageAccounts/santahq{suffix}/blobServices/default/containers/plans",
                "roleDefinitionId": "/providers/Microsoft.Authorization/roleDefinitions/ba92f5b4-2d11-453d-a403-e96b0029c9fe",
                "principalId": owned_principal}},
            {"id": "pull", "properties": {
                "scope": f"{base}/Microsoft.ContainerRegistry/registries/santahqr{suffix}",
                "roleDefinitionId": "/providers/Microsoft.Authorization/roleDefinitions/7f951dda-4ed3-4680-a7ca-43fe172d538d",
                "principalId": owned_principal}},
        ]
    out({"value": roles})
elif args[:2] == ["group", "delete"]:
    (state / "deleted").write_text("yes")
    out({})
elif args[:2] == ["group", "create"]:
    (state / "prepared").write_text("yes")
    out({})
elif args[:3] == ["deployment", "group", "what-if"]:
    if "--no-pretty-print" not in args:
        print("Note: human-readable output is not JSON")
    elif case == "bad-whatif-delete":
        out({"status": "Succeeded", "changes": [{"changeType": "Delete", "resourceId": base + "/Microsoft.Storage/storageAccounts/owned"}]})
    elif case == "bad-whatif-outside":
        out({"status": "Succeeded", "changes": [{"changeType": "Create", "resourceId": "/subscriptions/other/resourceGroups/other/providers/Microsoft.Storage/storageAccounts/other"}]})
    else:
        out({"status": "Succeeded", "changes": []})
elif args[:3] == ["deployment", "group", "create"]:
    out({})
elif args[:3] == ["deployment", "group", "show"]:
    out({"properties": {"provisioningState": "Succeeded"}})
elif args[:4] == ["acr", "config", "authentication-as-arm", "show"]:
    out({"status": "enabled"})
elif args[:2] == ["acr", "show"]:
    out({"loginServer": f"santahqr{suffix}.azurecr.io"})
elif args[:2] == ["acr", "build"]:
    out({"status": "Succeeded", "runId": "test-run",
         "outputImages": [{"registry": "other.azurecr.io" if case == "bad-registry" else f"santahqr{suffix}.azurecr.io",
                           "repository": "grinch-hq", "tag": "workshop",
                           "digest": "sha256:bad" if case == "bad-digest" else "sha256:" + "a" * 64}]})
else:
    print("Unexpected fake az request", file=sys.stderr)
    sys.exit(2)
'''


@unittest.skipUnless(shutil.which("bicep"), "Bicep CLI is not installed")
class TemplateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        result = subprocess.run(
            [shutil.which("bicep"), "build", str(TEMPLATE), "--stdout"],
            capture_output=True, text=True, timeout=60, check=True,
        )
        cls.template = json.loads(result.stdout)
        cls.resources = {r["type"]: r for r in cls.template["resources"]}

    def test_private_blob_and_delegated_subnets(self):
        storage = self.resources["Microsoft.Storage/storageAccounts"]
        self.assertEqual(storage["properties"]["publicNetworkAccess"], "Disabled")
        self.assertFalse(storage["properties"]["allowSharedKeyAccess"])
        self.assertFalse(storage["properties"]["allowBlobPublicAccess"])
        subnets = self.resources["Microsoft.Network/virtualNetworks"]["properties"]["subnets"]
        apps, endpoints = subnets
        self.assertEqual(apps["name"], "container-apps")
        self.assertEqual(apps["properties"]["addressPrefix"], "10.72.0.0/27")
        self.assertEqual(apps["properties"]["delegations"][0]["properties"]["serviceName"],
                         "Microsoft.App/environments")
        self.assertEqual(endpoints["name"], "private-endpoints")
        self.assertEqual(endpoints["properties"]["addressPrefix"], "10.72.0.32/27")
        pe = self.resources["Microsoft.Network/privateEndpoints"]
        self.assertEqual(pe["properties"]["privateLinkServiceConnections"][0]["properties"]["groupIds"],
                         ["blob"])
        self.assertIn("Microsoft.Network/privateEndpoints/privateDnsZoneGroups", self.resources)
        self.assertIn("Microsoft.Network/privateDnsZones/virtualNetworkLinks", self.resources)

    def test_manual_job_no_ingress_and_scoped_identity(self):
        env = self.resources["Microsoft.App/managedEnvironments"]["properties"]
        self.assertFalse(env["vnetConfiguration"]["internal"])
        self.assertEqual(env["workloadProfiles"][0]["workloadProfileType"], "Consumption")
        job = self.resources["Microsoft.App/jobs"]
        self.assertIn("deployJob", job["condition"])
        config = job["properties"]["configuration"]
        self.assertEqual(config["triggerType"], "Manual")
        self.assertEqual(config["replicaTimeout"], 180)
        self.assertEqual(config["replicaRetryLimit"], 0)
        self.assertEqual(config["manualTriggerConfig"], {"parallelism": 1, "replicaCompletionCount": 1})
        self.assertNotIn("ingress", config)
        self.assertNotIn("secrets", config)
        self.assertEqual(job["properties"]["template"]["containers"][0]["name"], "planner")
        self.assertIn("imageDigest", job["properties"]["template"]["containers"][0]["image"])
        registry = self.resources["Microsoft.ContainerRegistry/registries"]
        self.assertEqual(registry["sku"]["name"], "Basic")
        self.assertFalse(registry["properties"]["adminUserEnabled"])
        roles = [r for r in self.template["resources"]
                 if r["type"] == "Microsoft.Authorization/roleAssignments"]
        self.assertEqual(len(roles), 2)
        self.assertTrue(any("blobServices/containers" in r["scope"] and
                            "ba92f5b4-2d11-453d-a403-e96b0029c9fe" in r["properties"]["roleDefinitionId"]
                            for r in roles))
        self.assertTrue(any("ContainerRegistry/registries" in r["scope"] and
                            "7f951dda-4ed3-4680-a7ca-43fe172d538d" in r["properties"]["roleDefinitionId"]
                            for r in roles))


@unittest.skipUnless(shutil.which("pwsh"), "PowerShell 7 is not installed")
class DeploymentGuardTests(unittest.TestCase):
    def invoke(self, case="normal", action="Preview", approve=False, confirm=None, group=GROUP,
               real_jobs=False, script=SCRIPT, fake_az=FAKE_AZ):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            fake = path / "fake_az.py"
            fake.write_text(fake_az, encoding="utf-8")
            if os.name == "nt":
                shim = path / "az.cmd"
                shim.write_text(f'@echo off\r\n"{sys.executable}" "{fake}" %*\r\n', encoding="utf-8")
            else:
                shim = path / "az"
                shim.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{fake}" "$@"\n', encoding="utf-8")
                shim.chmod(0o755)
            env = os.environ.copy()
            env.update({"PATH": str(path) + os.pathsep + env["PATH"], "FAKE_AZ_DIR": str(path),
                        "FAKE_AZ_CASE": case, "FAKE_SUB": SUB, "FAKE_TENANT": TENANT,
                        "FAKE_PRINCIPAL": PRINCIPAL, "FAKE_GROUP": group, "FAKE_SESSION": SESSION})
            args = ["-Action", action, "-SubscriptionId", SUB, "-TenantId", TENANT,
                    "-PrincipalId", PRINCIPAL, "-ResourceGroupName", group,
                    "-NamePrefix", "santahq", "-Location", "northeurope", "-SessionId", SESSION]
            if approve:
                args.append("-Approve")
            if confirm is not None:
                args += ["-ConfirmResourceGroup", confirm]
            if real_jobs:
                cmd = [shutil.which("pwsh"), "-NoProfile", "-NonInteractive", "-File", str(script), *args]
            else:
                # Guard cases share the production logic without spawning hundreds of PowerShell jobs.
                harness = path / "invoke.ps1"
                harness.write_text(r'''
$ErrorActionPreference = 'Stop'
function Start-Job {
    [CmdletBinding()] param([scriptblock]$ScriptBlock, [object[]]$ArgumentList)
    [pscustomobject]@{ State = 'Completed'; Output = (& $ScriptBlock @ArgumentList) }
}
function Wait-Job { [CmdletBinding()] param($Job, [int]$Timeout) return $Job }
function Receive-Job { [CmdletBinding()] param($Job) return $Job.Output }
function Remove-Job { [CmdletBinding()] param($Job, [switch]$Force) }
$scriptArgs = ConvertFrom-Json -InputObject $env:FAKE_SCRIPT_ARGS -AsHashtable
& $env:FAKE_SCRIPT @scriptArgs
''', encoding="utf-8")
                values = {"Action": action, "SubscriptionId": SUB, "TenantId": TENANT,
                          "PrincipalId": PRINCIPAL, "ResourceGroupName": group,
                          "NamePrefix": "santahq", "Location": "northeurope", "SessionId": SESSION}
                if approve:
                    values["Approve"] = True
                if confirm is not None:
                    values["ConfirmResourceGroup"] = confirm
                env.update({"FAKE_SCRIPT": str(script), "FAKE_SCRIPT_ARGS": json.dumps(values)})
                cmd = [shutil.which("pwsh"), "-NoProfile", "-NonInteractive", "-File", str(harness)]
            result = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=120)
            calls_path = path / "calls.jsonl"
            calls = ([json.loads(line) for line in calls_path.read_text(encoding="utf-8").splitlines()]
                     if calls_path.exists() else [])
            return result, calls

    def assert_no_writes(self, calls):
        writes = [c for c in calls if c[:2] in (["group", "create"], ["group", "delete"], ["acr", "build"])
                  or c[:3] == ["deployment", "group", "create"]]
        self.assertEqual(writes, [])

    def test_refuses_unapproved_or_wrong_identity(self):
        for kwargs in ({"action": "Deploy"}, {"action": "Cleanup", "approve": True, "confirm": "wrong"},
                       {"case": "identity", "action": "Deploy", "approve": True},
                       {"case": "provider", "action": "Deploy", "approve": True}):
            with self.subTest(kwargs=kwargs):
                result, calls = self.invoke(**kwargs)
                self.assertNotEqual(result.returncode, 0)
                self.assert_no_writes(calls)

    def test_refuses_other_groups_and_unexpected_inventory(self):
        for case in ("tags", "resource", "role"):
            with self.subTest(case=case):
                result, calls = self.invoke(case=case, action="Cleanup", approve=True, confirm=GROUP)
                self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assert_no_writes(calls)
        result, calls = self.invoke(action="Cleanup", approve=True,
                                    group="rg-unrelated-test", confirm="rg-unrelated-test")
        self.assertNotEqual(result.returncode, 0)
        self.assert_no_writes(calls)

    def test_preview_is_read_only(self):
        for case in ("new", "normal"):
            with self.subTest(case=case):
                result, calls = self.invoke(case=case, real_jobs=(case == "normal"))
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assert_no_writes(calls)
                self.assertEqual(any(c[:3] == ["deployment", "group", "what-if"] for c in calls),
                                 case == "normal")

    def test_new_group_race_is_not_intentionally_reused(self):
        result, calls = self.invoke(case="race", action="Prepare", approve=True)
        self.assertNotEqual(result.returncode, 0)
        self.assert_no_writes(calls)

    def test_prepare_creates_only_the_explicit_tagged_group(self):
        result, calls = self.invoke(case="new", action="Prepare", approve=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        creates = [c for c in calls if c[:2] == ["group", "create"]]
        self.assertEqual(len(creates), 1)
        self.assertEqual(creates[0][creates[0].index("--name") + 1], GROUP)
        self.assertIn("purpose=operation-save-christmas-grinch-hq", creates[0])
        self.assertIn("session=" + SESSION, creates[0])
        self.assertFalse(any(c[:3] == ["deployment", "group", "create"] for c in calls))

    def test_cleanup_deletes_only_confirmed_owned_group(self):
        result, calls = self.invoke(action="Cleanup", approve=True, confirm=GROUP)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        deletes = [c for c in calls if c[:2] == ["group", "delete"]]
        self.assertEqual(len(deletes), 1)
        self.assertEqual(deletes[0][deletes[0].index("--name") + 1], GROUP)
        self.assertIn("--no-wait", deletes[0])

    def test_cleanup_verifies_endpoint_nic_and_scoped_roles(self):
        result, calls = self.invoke(case="owned", action="Cleanup", approve=True, confirm=GROUP)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(sum(c[:2] == ["group", "delete"] for c in calls), 1)
        result, calls = self.invoke(case="external-nic", action="Cleanup", approve=True, confirm=GROUP)
        self.assertNotEqual(result.returncode, 0)
        self.assert_no_writes(calls)

    def test_deploy_builds_and_pins_exact_run_digest(self):
        result, calls = self.invoke(action="Deploy", approve=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        builds = [c for c in calls if c[:2] == ["acr", "build"]]
        self.assertEqual(len(builds), 1)
        self.assertIn("--no-logs", builds[0])
        self.assertEqual(builds[0][builds[0].index("--timeout") + 1], "900")
        creates = [c for c in calls if c[:3] == ["deployment", "group", "create"]]
        self.assertEqual(len(creates), 2)
        self.assertIn("deployJob=true", creates[1])
        self.assertIn("imageDigest=sha256:" + "a" * 64, creates[1])
        self.assertIn("--execution $execution", result.stdout)
        self.assertIn("--resource-group " + GROUP, result.stdout)

    def test_bad_build_digest_cannot_deploy_job(self):
        for case in ("bad-digest", "bad-registry"):
            with self.subTest(case=case):
                result, calls = self.invoke(case=case, action="Deploy", approve=True)
                self.assertNotEqual(result.returncode, 0)
                creates = [c for c in calls if c[:3] == ["deployment", "group", "create"]]
                self.assertEqual(len(creates), 1)
                self.assertNotIn("deployJob=true", creates[0])

    def test_unsafe_whatif_never_deploys(self):
        for case in ("bad-whatif-delete", "bad-whatif-outside"):
            with self.subTest(case=case):
                result, calls = self.invoke(case=case, action="Deploy", approve=True)
                self.assertNotEqual(result.returncode, 0)
                self.assert_no_writes(calls)


FAKE_SOC_AZ = FAKE_AZ.replace("operation-save-christmas-grinch-hq", "operation-save-christmas-soc").replace(
    '"session": session, "namePrefix": "santahq"', '"session": session, "namePrefix": "santahq", "principal": os.environ["FAKE_PRINCIPAL"]'
).replace(
    'elif args[:2] == ["resource", "list"]:',
    '''elif args[:2] == ["resource", "list"] and case == "soc-owned":
    out([{"id": f"{base}/Microsoft.OperationalInsights/workspaces/santahq-law-{suffix}", "tags": tags},
         {"id": f"{base}/Microsoft.Insights/dataCollectionRules/santahq-dcr-{suffix}", "tags": tags}])
elif args[:2] == ["resource", "list"]:'''
).replace(
    'out({"value": roles})',
    '''if case in ("soc-owned", "soc-other-user", "soc-broad-role", "soc-reader", "soc-reader-group"):
        roles = [{"id": "ingest", "properties": {
            "scope": f"{base}/Microsoft.Insights/dataCollectionRules/santahq-dcr-{suffix}",
            "roleDefinitionId": "/providers/Microsoft.Authorization/roleDefinitions/" +
                ("owner" if case == "soc-broad-role" else "3913510d-42f4-4e42-8a64-420c390055eb"),
            "principalId": owned_principal if case == "soc-other-user" else os.environ["FAKE_PRINCIPAL"]}}]
    if case in ("soc-reader", "soc-reader-group"):
        roles.append({"id": "reader", "properties": {
            "scope": f"/subscriptions/{sub}/resourceGroups/{group}" if case == "soc-reader-group" else
                f"{base}/Microsoft.OperationalInsights/workspaces/santahq-law-{suffix}",
            "roleDefinitionId": "/providers/Microsoft.Authorization/roleDefinitions/73c42c96-874c-492b-b04d-ab87d138a893",
            "principalId": os.environ["FAKE_PRINCIPAL"]}})
    out({"value": roles})'''
).replace(
    'out({"properties": {"provisioningState": "Succeeded"}})',
    'out({"properties": {"provisioningState": "Succeeded", "outputs": {"workspaceCustomerId": {"value": "workspace-guid"}}}})'
)


@unittest.skipUnless(shutil.which("pwsh"), "PowerShell 7 is not installed")
class SocDeploymentGuardTests(unittest.TestCase):
    def invoke(self, **kwargs):
        return DeploymentGuardTests.invoke(self, script=ROOT / "infra" / "soc" / "deploy.ps1",
                                           fake_az=FAKE_SOC_AZ, **kwargs)

    def test_denials_never_write(self):
        for kwargs in ({"action": "Deploy"}, {"case": "identity"}, {"case": "provider"},
                       {"case": "tags"}, {"case": "resource"}, {"case": "role"},
                       {"case": "soc-other-user"}, {"case": "soc-broad-role"}, {"case": "soc-reader-group"},
                       {"case": "race", "action": "Prepare", "approve": True},
                       {"case": "bad-whatif-delete"}, {"case": "bad-whatif-outside"},
                       {"action": "Cleanup", "approve": True, "confirm": "wrong"}):
            with self.subTest(kwargs=kwargs):
                result, calls = self.invoke(**kwargs)
                self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
                DeploymentGuardTests.assert_no_writes(self, calls)

    def test_prepare_preview_deploy_and_cleanup(self):
        for action, case in (("Prepare", "new"), ("Preview", "soc-owned"),
                             ("Deploy", "soc-owned"), ("Cleanup", "soc-owned")):
            with self.subTest(action=action):
                result, calls = self.invoke(action=action, case=case, approve=action != "Preview",
                                            confirm=GROUP if action == "Cleanup" else None)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertFalse(any(c[:2] == ["acr", "build"] for c in calls))
                if action == "Preview":
                    DeploymentGuardTests.assert_no_writes(self, calls)
                if action == "Prepare":
                    create = next(c for c in calls if c[:2] == ["group", "create"])
                    self.assertIn("purpose=operation-save-christmas-soc", create)
                    self.assertIn("principal=" + PRINCIPAL, create)
                if action == "Deploy":
                    create = next(c for c in calls if c[:3] == ["deployment", "group", "create"])
                    self.assertIn("sessionTag=" + SESSION, create)
                    self.assertIn("Workspace customer ID: workspace-guid", result.stdout)
                if action == "Cleanup":
                    self.assertEqual(sum(c[:2] == ["group", "delete"] for c in calls), 1)

    def test_workspace_reader_does_not_block_owned_cleanup(self):
        result, calls = self.invoke(action="Cleanup", case="soc-reader", approve=True, confirm=GROUP)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(sum(c[:2] == ["group", "delete"] for c in calls), 1)


if __name__ == "__main__":
    unittest.main()
