#requires -Version 7.0
<#
Isolated participant SOC deployment. No subscription changes or paid security plans.
See docs/azure-soc.md. Writes require approval; cleanup also requires the exact group.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidateSet('Preview', 'Prepare', 'Deploy', 'Cleanup')][string]$Action,
    [Parameter(Mandatory)][guid]$SubscriptionId,
    [Parameter(Mandatory)][guid]$TenantId,
    [Parameter(Mandatory)][guid]$PrincipalId,
    [Parameter(Mandatory)][ValidatePattern('^rg-savechristmas-[a-z0-9-]{3,65}$')][string]$ResourceGroupName,
    [Parameter(Mandatory)][ValidatePattern('^[a-z][a-z0-9]{2,9}$')][string]$NamePrefix,
    [Parameter(Mandatory)][ValidatePattern('^[a-z0-9]{2,30}$')][string]$Location,
    [Parameter(Mandatory)][ValidatePattern('^[a-z0-9-]{4,40}$')][string]$SessionId,
    [switch]$Approve,
    [string]$ConfirmResourceGroup = ''
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$purpose = 'operation-save-christmas-soc'
if ($Action -ne 'Preview' -and -not $Approve) { throw 'Writes require explicit -Approve.' }
if ($Action -eq 'Cleanup' -and $ConfirmResourceGroup -cne $ResourceGroupName) {
    throw 'Cleanup requires -ConfirmResourceGroup with the exact group name.'
}
$sub = $SubscriptionId.ToString()
$tenant = $TenantId.ToString()
$principal = $PrincipalId.ToString()
$groupId = "/subscriptions/$sub/resourceGroups/$ResourceGroupName"
$sha = [Security.Cryptography.SHA256]::HashData([Text.Encoding]::UTF8.GetBytes("$sub/$($ResourceGroupName.ToLowerInvariant())/$SessionId"))
$suffix = [Convert]::ToHexString($sha).Substring(0, 8).ToLowerInvariant()
$workspace = "$NamePrefix-law-$suffix"
$dcr = "$NamePrefix-dcr-$suffix"
$workspaceId = "$groupId/providers/Microsoft.OperationalInsights/workspaces/$workspace"
$dcrId = "$groupId/providers/Microsoft.Insights/dataCollectionRules/$dcr"
$template = Join-Path $PSScriptRoot 'main.bicep'
$params = @("workspaceName=$workspace", "dcrName=$dcr", "ingestionPrincipalId=$principal",
    "sessionTag=$SessionId", "location=$Location")

function Invoke-AzJson {
    param([Parameter(Mandatory)][string[]]$Arguments, [int]$TimeoutSeconds = 120)
    $worker = Start-Job -ScriptBlock {
        param([string[]]$Arguments)
        $lines = @(& az @Arguments --only-show-errors --output json 2>&1 | ForEach-Object { "$_" })
        [pscustomobject]@{ Code = $LASTEXITCODE; Text = ($lines -join "`n") }
    } -ArgumentList (,$Arguments)
    try {
        if (-not (Wait-Job $worker -Timeout $TimeoutSeconds)) {
            Stop-Job $worker
            throw 'Azure CLI timed out; outcome may be unknown. Inspect Azure before retrying.'
        }
        $result = Receive-Job $worker
        if ($worker.State -ne 'Completed' -or $null -eq $result -or $result.Code -ne 0) {
            $detail = if ($null -ne $result) { $result.Text } else { 'No CLI result' }
            throw "Azure CLI failed ($($Arguments[0..1] -join ' ')): $detail"
        }
        if ([string]::IsNullOrWhiteSpace($result.Text)) { return $null }
        return ($result.Text | ConvertFrom-Json -AsHashtable -ErrorAction Stop)
    } finally { Remove-Job $worker -Force -ErrorAction SilentlyContinue }
}
function Assert-Identity {
    $cloud = Invoke-AzJson @('cloud', 'show')
    $account = Invoke-AzJson @('account', 'show')
    $user = Invoke-AzJson @('ad', 'signed-in-user', 'show')
    if ($cloud.name -cne 'AzureCloud' -or $account.id -ine $sub -or $account.tenantId -ine $tenant -or
        $account.user.type -cne 'user' -or $user.id -ine $principal) {
        throw 'Selected cloud, subscription, tenant or signed-in user differs; no account switch was made.'
    }
}
function Get-GroupExists {
    return [bool](Invoke-AzJson @('group', 'exists', '--subscription', $sub, '--name', $ResourceGroupName))
}
function Assert-OwnedGroup {
    $group = Invoke-AzJson @('group', 'show', '--subscription', $sub, '--name', $ResourceGroupName)
    if ($group.location -ine $Location -or $null -eq $group.tags -or $group.tags.purpose -cne $purpose -or
        $group.tags.session -cne $SessionId -or $group.tags.namePrefix -cne $NamePrefix -or
        $group.tags.principal -ine $principal) {
        throw 'Wrong location or purpose/session/namePrefix/principal ownership tags; refusing reuse or deletion.'
    }
}
function Assert-Inventory {
    $resources = @(Invoke-AzJson @('resource', 'list', '--subscription', $sub, '--resource-group', $ResourceGroupName))
    $known = @($workspaceId, "$workspaceId/tables/SantaWorkshop_CL", $dcrId)
    foreach ($resource in $resources) {
        if ($resource.id -notin $known) { throw "Unexpected resource; refusing changes: $($resource.id)" }
        if ($resource.id -in @($workspaceId, $dcrId) -and ($null -eq $resource.tags -or
            $resource.tags.purpose -cne $purpose -or $resource.tags.session -cne $SessionId)) {
            throw "Resource lacks expected ownership tags: $($resource.id)"
        }
    }
    $rolePath = "$groupId/providers/Microsoft.Authorization/roleAssignments"
    $next = "https://management.azure.com${rolePath}?api-version=2022-04-01"
    for ($page = 0; $null -ne $next -and $page -lt 100; $page++) {
        $uri = [uri]$next
        if ($uri.Scheme -cne 'https' -or $uri.Host -cne 'management.azure.com' -or $uri.AbsolutePath -ine $rolePath) {
            throw 'Unexpected role-assignment pagination URL.'
        }
        $result = Invoke-AzJson @('rest', '--method', 'get', '--url', $next)
        foreach ($role in @($result.value)) {
            $p = $role.properties
            if ($p.scope -ine $groupId -and $p.scope -inotlike "$groupId/*") { continue }
            $ingestion = $p.scope -ieq $dcrId -and $p.roleDefinitionId -ilike '*/3913510d-42f4-4e42-8a64-420c390055eb'
            $reader = $p.scope -ieq $workspaceId -and $p.roleDefinitionId -ilike '*/73c42c96-874c-492b-b04d-ab87d138a893'
            if ($p.principalId -ine $principal -or -not ($ingestion -or $reader)) {
                throw "Unexpected role assignment; ask its owner to review: $($role.id)"
            }
        }
        $next = if ($result.ContainsKey('nextLink') -and $result.nextLink) { $result.nextLink } else { $null }
    }
    if ($null -ne $next) { throw 'Role inventory exceeded pagination limit.' }
    Write-Host "Inventory verified: $($resources.Count) resources; only selected-user DCR publisher/workspace reader grants allowed."
}
function Assert-Target {
    Assert-Identity
    if (-not (Get-GroupExists)) { throw 'Expected target group does not exist.' }
    Assert-OwnedGroup
    Assert-Inventory
}
function Get-Preview {
    $changes = Invoke-AzJson (@('deployment', 'group', 'what-if', '--subscription', $sub,
        '--resource-group', $ResourceGroupName, '--template-file', $template, '--no-pretty-print', '--parameters') + $params) 1200
    if ($null -eq $changes -or $changes.status -ne 'Succeeded' -or -not $changes.ContainsKey('changes')) {
        throw 'ARM what-if did not return a successful complete result.'
    }
    foreach ($change in @($changes.changes)) {
        if ($change.resourceId -inotlike "$groupId/providers/*" -or
            $change.changeType -notin @('Create', 'Modify', 'NoChange', 'Ignore')) {
            throw "Unsafe what-if change: $($change.resourceId) ($($change.changeType))"
        }
    }
    Write-Host ($changes | ConvertTo-Json -Depth 100)
}

Assert-Identity
foreach ($provider in @('Microsoft.OperationalInsights', 'Microsoft.Insights', 'Microsoft.Authorization', 'Microsoft.Resources')) {
    if ((Invoke-AzJson @('provider', 'show', '--subscription', $sub, '--namespace', $provider)).registrationState -cne 'Registered') {
        throw "Provider $provider is not Registered; request authorization and stop."
    }
}
$exists = Get-GroupExists
if ($exists) { Assert-OwnedGroup; Assert-Inventory }
Write-Host "Target: $sub / $ResourceGroupName / $Location / session $SessionId"
Write-Host "Names: workspace=$workspace dcr=$dcr"
if ($Action -eq 'Cleanup') {
    if (-not $exists) { throw 'Target group does not exist; nothing deleted.' }
    Assert-Target
    $null = Invoke-AzJson @('group', 'delete', '--subscription', $sub, '--name', $ResourceGroupName, '--yes', '--no-wait')
    for ($i = 0; $i -lt 120; $i++) {
        if (-not (Get-GroupExists)) { Write-Host 'Owned group deletion completed.'; return }
        Start-Sleep -Seconds 10
    }
    throw 'Deletion accepted but not completed in polling window; inspect before retrying.'
}
if ($Action -eq 'Preview') {
    if ($exists) { Get-Preview } else { Write-Host 'No group exists. Run Prepare, then Preview for ARM what-if.' }
    return
}
if ($Action -eq 'Prepare') {
    if ($exists) { throw 'Prepare never retags an existing group.' }
    Assert-Identity
    if (Get-GroupExists) { throw 'Group appeared during preflight; refusing reuse.' }
    $null = Invoke-AzJson @('group', 'create', '--subscription', $sub, '--name', $ResourceGroupName,
        '--location', $Location, '--tags', "purpose=$purpose", "session=$SessionId", "namePrefix=$NamePrefix", "principal=$principal")
    Assert-Target
    Write-Host 'Tagged empty group prepared. Run Preview and review before Deploy.'
    return
}
if (-not $exists) { throw 'Run Prepare, then Preview before Deploy.' }
Assert-Target
Get-Preview
Assert-Target
$null = Invoke-AzJson (@('deployment', 'group', 'create', '--subscription', $sub, '--resource-group', $ResourceGroupName,
    '--name', 'santa-soc', '--template-file', $template, '--no-wait', '--parameters') + $params)
for ($i = 0; $i -lt 120; $i++) {
    $deployment = Invoke-AzJson @('deployment', 'group', 'show', '--subscription', $sub,
        '--resource-group', $ResourceGroupName, '--name', 'santa-soc')
    $state = $deployment.properties.provisioningState
    if ($state -eq 'Succeeded') {
        Write-Host "Deployment complete. Workspace customer ID: $($deployment.properties.outputs.workspaceCustomerId.value)"
        Write-Host 'No events uploaded. Preview your local export before consent and upload.'
        return
    }
    if ($state -in @('Failed', 'Canceled')) { throw "Deployment ended in $state; inspect Azure before retrying." }
    Start-Sleep -Seconds 10
}
throw 'Deployment outcome unknown after polling window; inspect Azure before retrying.'
