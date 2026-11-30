/**
 * @file Dispatch rate-limited batches of validation runs for open theme requests.
 */

const {
  APPROVE_QUEUE_LABEL,
  APPROVE_THEME_LABEL,
  listOpenIssuesWithLabel
} = require('./approval-queue.js')
const {delay, issueParams, repoParams} = require('./github-issue.js')
const {retryRateLimitedRequests} = require('./github-rate-limit.js')

const APPROVAL_LABELS = new Set([APPROVE_QUEUE_LABEL, APPROVE_THEME_LABEL])
const REQUEST_THEME_LABEL = 'request-theme'
const WORKFLOW_ID = 'auto-update-db.yml'
const BATCH_SIZE = 10
const BATCH_INTERVAL_MS = 60000
const POLL_INTERVAL_MS = 15000
const BATCH_TIMEOUT_MS = 20 * 60 * 1000
// A batch uses GitHub requests for duplicate checks, label updates, and comments.
// Leave headroom for those requests and concurrent issue and approval workflows.
const MIN_BOT_REQUESTS = 500

/**
 * Get a label name from an issue API response.
 *
 * @param {string|{name: string}} label Issue label.
 * @returns {string} Label name.
 */
function issueLabelName(label) {
  return typeof label === 'string' ? label : label.name
}

/**
 * Check whether a theme request is queued or active in approval.
 *
 * @param {object} issue Issue API response.
 * @returns {boolean} Whether the issue is in approval.
 */
function isIssueInApproval(issue) {
  return issue.labels.some(label => APPROVAL_LABELS.has(issueLabelName(label)))
}

/**
 * Load the current issue and check eligibility again just before validation.
 *
 * @param {object} options Options supplied by actions/github-script.
 * @returns {Promise<object|null>} Open theme request eligible for validation.
 */
async function loadThemeRequest({github, context}) {
  retryRateLimitedRequests(github)
  const {data: issue} = await github.rest.issues.get(issueParams(context))
  if (issue.state === 'open' && !issue.pull_request && !isIssueInApproval(issue) &&
      issue.labels.some(label => issueLabelName(label) === REQUEST_THEME_LABEL)) {
    return issue
  }
  return null
}

/**
 * Pause dispatching while the bot cannot safely process another batch.
 *
 * @param {object} botGithub Octokit authenticated as the bot used by validation runs.
 */
async function waitForBotBudget(botGithub) {
  while (true) {
    const {data: {resources: {core}}} = await botGithub.rest.rateLimit.get() // NOSONAR javascript:S9382
    if (core.remaining >= Math.min(MIN_BOT_REQUESTS, core.limit)) {
      return
    }
    const waitMs = Math.max(1000, core.reset * 1000 - Date.now() + 1000)
    const resetAt = new Date(core.reset * 1000).toISOString()
    console.log(`Bot quota has ${core.remaining} requests left. Waiting until ${resetAt}`)
    await delay(waitMs) // NOSONAR javascript:S9382: Wait for the bot's quota to reset before rechecking.
  }
}

/**
 * Poll for the expected attempts of a batch of dispatched runs.
 *
 * @param {object} options Client, run parameters, creation time, and expected attempts.
 * @returns {Promise<object[]>} Completed runs.
 */
async function waitForBatch({github, params, created, attempts}) {
  const startedAt = Date.now()
  while (true) {
    const runs = await github.paginate(github.rest.actions.listWorkflowRuns, { // NOSONAR javascript:S9382
      ...params,
      created,
      event: 'workflow_dispatch',
      per_page: 100
    })
    const completed = runs.filter(run =>
      run.status === 'completed' && run.run_attempt >= attempts.get(run.id)
    )
    if (completed.length === attempts.size) {
      return completed
    }
    if (Date.now() - startedAt >= BATCH_TIMEOUT_MS) {
      throw new Error(`Timed out waiting for auto-update runs ${[...attempts.keys()].join(', ')}`)
    }
    await delay(POLL_INTERVAL_MS) // NOSONAR javascript:S9382: Space polling requests.
  }
}

/**
 * Dispatch a batch, wait for it, and retry failed runs once.
 *
 * @param {object} options Clients, workflow parameters, and issues for this batch.
 * @returns {Promise<object[]>} Runs whose final attempt was unsuccessful.
 */
async function recheckBatch({github, botGithub, context, ref, issues}) {
  await waitForBotBudget(botGithub)
  const repo = repoParams(context)
  const params = {...repo, workflow_id: WORKFLOW_ID}
  const startedAt = Date.now()
  const created = `>=${new Date(startedAt - 60000).toISOString()}`
  const attempts = new Map()
  for (const issue of issues) {
    const {data} = await github.rest.actions.createWorkflowDispatch({ // NOSONAR javascript:S9382
      ...params,
      ref,
      inputs: {issue_number: String(issue.number)}
    })
    attempts.set(data.workflow_run_id, 1)
    console.log(`Re-checking issue #${issue.number} in ${data.html_url}`)
    await delay(1000) // NOSONAR javascript:S9382: Space GitHub writes.
  }

  const completed = await waitForBatch({github, params, created, attempts})
  const failures = completed.filter(run => run.conclusion === 'failure')
  const results = completed.filter(run => run.conclusion !== 'failure')
  if (failures.length > 0) {
    await waitForBotBudget(botGithub)
    const retryAttempts = new Map()
    for (const run of failures) {
      await github.rest.actions.reRunWorkflowFailedJobs({...repo, run_id: run.id}) // NOSONAR javascript:S9382
      retryAttempts.set(run.id, run.run_attempt + 1)
      await delay(1000) // NOSONAR javascript:S9382: Space GitHub writes.
    }
    results.push(...await waitForBatch({github, params, created, attempts: retryAttempts}))
  }

  await delay(Math.max(0, startedAt + BATCH_INTERVAL_MS - Date.now()))
  return results.filter(run => run.conclusion !== 'success')
}

/**
 * Re-check eligible theme requests while staying within the GitHub API limits.
 *
 * @param {object} options Options supplied by actions/github-script.
 * @param {object} options.github Octokit client with permission to dispatch and re-run workflows.
 * @param {object} options.botGithub Octokit client using the bot account that validates requests.
 * @param {import('./github-issue.js').GitHubScriptContext} options.context Actions context.
 * @param {string} options.ref Branch or tag to dispatch the validation workflow on.
 * @returns {Promise<number>} Number of re-checked theme requests.
 */
async function recheckThemeRequests({github, botGithub, context, ref}) {
  retryRateLimitedRequests(github)
  retryRateLimitedRequests(botGithub)
  const issues = await listOpenIssuesWithLabel({github, context, label: REQUEST_THEME_LABEL})
  const eligible = issues.filter(issue => !issue.pull_request && !isIssueInApproval(issue))
  const failures = []
  for (let index = 0; index < eligible.length; index += BATCH_SIZE) {
    const batch = eligible.slice(index, index + BATCH_SIZE)
    failures.push(...await recheckBatch({github, botGithub, context, ref, issues: batch})) // NOSONAR javascript:S9382
  }
  if (failures.length > 0) {
    throw new Error(`Re-checks failed for ${failures.length} of ${eligible.length} requests: ${
      failures.map(run => `${run.html_url} (${run.conclusion})`).join(', ')
    }`)
  }
  return eligible.length
}

module.exports = {loadThemeRequest, recheckThemeRequests}
