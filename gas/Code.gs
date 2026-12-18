/**
 * Google Apps Script 15-minute scheduler template for kles-ipad-monitor.
 *
 * Required Script Properties (Project Settings -> Script Properties):
 * - GITHUB_REPO   : "owner/repo" (e.g. "cp19810129/kles-ipad-monitor")
 * - GITHUB_TOKEN  : Fine-grained PAT with Actions (Read & Write) permission
 *
 * Optional Script Properties:
 * - WORKFLOW_FILE : Workflow filename (default: "monitor.yml")
 * - WORKFLOW_REF  : Branch name (default: "main")
 */

function triggerMonitorWorkflow() {
  var props = PropertiesService.getScriptProperties();
  var repo = (props.getProperty('GITHUB_REPO') || '').trim();
  var token = (props.getProperty('GITHUB_TOKEN') || '').trim();
  var workflowFile = (props.getProperty('WORKFLOW_FILE') || 'monitor.yml').trim();
  var ref = (props.getProperty('WORKFLOW_REF') || 'main').trim();

  if (!repo || !token) {
    throw new Error('Missing GITHUB_REPO or GITHUB_TOKEN in ScriptProperties.');
  }

  var url = 'https://api.github.com/repos/' + repo + '/actions/workflows/' + workflowFile + '/dispatches';
  var options = {
    method: 'post',
    contentType: 'application/json',
    headers: {
      Authorization: 'Bearer ' + token,
      Accept: 'application/vnd.github+json',
      'X-GitHub-Api-Version': '2022-11-28',
    },
    payload: JSON.stringify({ ref: ref }),
    muteHttpExceptions: true,
  };

  var resp = UrlFetchApp.fetch(url, options);
  var code = resp.getResponseCode();
  if (code !== 204) {
    throw new Error('workflow_dispatch failed with HTTP status ' + code);
  }
  Logger.log('workflow_dispatch triggered successfully (HTTP 204).');
}

function setup15MinTrigger() {
  clearTriggers();
  ScriptApp.newTrigger('triggerMonitorWorkflow')
    .timeBased()
    .everyMinutes(15)
    .create();
  Logger.log('15-minute time-based trigger created.');
}

function clearTriggers() {
  var triggers = ScriptApp.getProjectTriggers();
  for (var i = 0; i < triggers.length; i += 1) {
    if (triggers[i].getHandlerFunction() === 'triggerMonitorWorkflow') {
      ScriptApp.deleteTrigger(triggers[i]);
    }
  }
}
