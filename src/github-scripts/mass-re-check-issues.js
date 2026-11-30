/**
 * @file Re-triggers validation for open theme requests that are outside approval.
 */

const {
  APPROVE_QUEUE_LABEL,
  APPROVE_THEME_LABEL,
  listOpenIssuesWithLabel
} = require('./approval-queue.js')
const {delay, issueParams} = require('./github-issue.js')
const {retryRateLimitedRequests} = require('./github-rate-limit.js')

const APPROVAL_LABELS = new Set([APPROVE_QUEUE_LABEL, APPROVE_THEME_LABEL])
const REQUEST_THEME_LABEL = 'request-theme'
const LABEL_WRITE_INTERVAL_MS = 1000
const RECHECK_INTERVAL_MS = 10000
// Keep capacity available for validation runs already queued and for ordinary bot work.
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
 * Determine whether a theme request is queued or active in the approval flow.
 *
 * @param {object} issue Issue API response.
 * @returns {boolean} Whether the issue is in approval.
 */
function isIssueInApproval(issue) {
  return issue.labels.some(label => APPROVAL_LABELS.has(issueLabelName(label)))
}

/**
 * Wait for the bot's hourly API quota before triggering more validation work.
 *
 * @param {object} github Octokit client authenticated as the validation bot.
 * @returns {Promise<void>} Resolves when the bot has capacity to continue.
 */
async function waitForBotBudget(github) {
  while (true) {
    const {data: {resources: {core}}} = await github.rest.rateLimit.get() // NOSONAR javascript:S9382
    if (core.remaining >= Math.min(MIN_BOT_REQUESTS, core.limit)) {
      return
    }
    const resetAt = new Date(core.reset * 1000).toISOString()
    const waitMs = Math.max(1000, core.reset * 1000 - Date.now() + 1000)
    console.log(`Bot quota has ${core.remaining} requests left. Waiting until ${resetAt}`)
    await delay(waitMs) // NOSONAR javascript:S9382: Wait for the bot's quota to reset before rechecking.
  }
}

/**
 * Re-apply the request label one issue at a time, leaving time between validation runs.
 *
 * @param {object} options Options supplied by actions/github-script.
 * @param {object} options.github Authenticated Octokit client from actions/github-script.
 * @param {import('./github-issue.js').GitHubScriptContext} options.context The actions/github-script context object.
 * @returns {Promise<number>} Number of theme requests re-triggered.
 */
async function recheckThemeRequests({github, context}) {
  retryRateLimitedRequests(github)
  const issues = await listOpenIssuesWithLabel({github, context, label: REQUEST_THEME_LABEL})
  const issuesToRecheck = issues.filter(issue => !issue.pull_request && !isIssueInApproval(issue))
  let rechecked = 0
  let nextRecheckAt = 0

  for (const {number} of issuesToRecheck) {
    const waitMs = nextRecheckAt - Date.now()
    if (waitMs > 0) {
      await delay(waitMs) // NOSONAR javascript:S9382: Keep downstream jobs from starting in a burst.
    }
    await waitForBotBudget(github) // NOSONAR javascript:S9382

    // A request can close or enter approval while waiting for its turn.
    const params = issueParams(context, number)
    const {data: issue} = await github.rest.issues.get(params) // NOSONAR javascript:S9382
    if (issue.state !== 'open' || isIssueInApproval(issue) ||
        !issue.labels.some(label => issueLabelName(label) === REQUEST_THEME_LABEL)) {
      continue
    }

    await github.rest.issues.removeLabel({...params, name: REQUEST_THEME_LABEL}) // NOSONAR javascript:S9382
    await delay(LABEL_WRITE_INTERVAL_MS) // NOSONAR javascript:S9382: Space consecutive label writes.
    await github.rest.issues.addLabels({...params, labels: [REQUEST_THEME_LABEL]}) // NOSONAR javascript:S9382
    nextRecheckAt = Date.now() + RECHECK_INTERVAL_MS
    rechecked++
  }

  return rechecked
}

module.exports = {
  isIssueInApproval,
  issueLabelName,
  recheckThemeRequests
}
