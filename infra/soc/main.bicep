targetScope = 'resourceGroup'

@description('New, dedicated Log Analytics workspace name.')
param workspaceName string
@description('New, dedicated direct DCR name.')
param dcrName string
@description('Object ID of the explicitly selected signed-in user.')
param ingestionPrincipalId string
@description('Ownership marker for the isolated participant session.')
param sessionTag string
param location string = resourceGroup().location

var ownershipTags = {
  purpose: 'operation-save-christmas-soc'
  session: sessionTag
}

var columns = [
  { name: 'TimeGenerated', type: 'datetime' }
  { name: 'BatchId', type: 'string' }
  { name: 'RunId', type: 'string' }
  { name: 'Actor', type: 'string' }
  { name: 'Surface', type: 'string' }
  { name: 'Action', type: 'string' }
  { name: 'Target', type: 'string' }
  { name: 'Result', type: 'string' }
]

resource workspace 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: workspaceName
  location: location
  tags: ownershipTags
  properties: {
    sku: { name: 'PerGB2018' }
    retentionInDays: 30
    workspaceCapping: { dailyQuotaGb: 1 }
  }
}

resource table 'Microsoft.OperationalInsights/workspaces/tables@2022-10-01' = {
  parent: workspace
  name: 'SantaWorkshop_CL'
  properties: {
    schema: {
      name: 'SantaWorkshop_CL'
      columns: columns
    }
    retentionInDays: 30
    totalRetentionInDays: 30
  }
}

resource dcr 'Microsoft.Insights/dataCollectionRules@2024-03-11' = {
  name: dcrName
  location: location
  tags: ownershipTags
  kind: 'Direct'
  properties: {
    streamDeclarations: {
      'Custom-SantaWorkshop': { columns: columns }
    }
    destinations: {
      logAnalytics: [{ name: 'workspace', workspaceResourceId: workspace.id }]
    }
    dataFlows: [{
      streams: ['Custom-SantaWorkshop']
      destinations: ['workspace']
      transformKql: 'source'
      outputStream: 'Custom-SantaWorkshop_CL'
    }]
  }
  dependsOn: [table]
}

// Microsoft documents Monitoring Metrics Publisher for Logs Ingestion API.
resource ingestionRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(dcr.id, ingestionPrincipalId, '3913510d-42f4-4e42-8a64-420c390055eb')
  scope: dcr
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '3913510d-42f4-4e42-8a64-420c390055eb')
    principalId: ingestionPrincipalId
    principalType: 'User'
  }
}

output workspaceId string = workspace.id
output workspaceCustomerId string = workspace.properties.customerId
output dcrId string = dcr.id
output dcrImmutableId string = dcr.properties.immutableId
output ingestionEndpoint string = dcr.properties.endpoints.logsIngestion
