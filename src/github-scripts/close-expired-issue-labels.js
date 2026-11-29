/**
 * @file Closes open issues whose question or exception label has been present for seven days.
 */

const {issueParams, repoParams} = require('./github-issue.js')

const EXPIRING_LABELS = ['question', 'exception']
const LABEL_AGE_MS = 7 * 24 * 60 * 60 * 1000

/**
 * Close open issues based on the age of their current labels.
 *
 * @param {object} options Options supplied by actions/github-script.
 * @param {object} options.github Octokit client authenticated with the workflow token for reads.
 * @param {object} options.botGithub Octokit client authenticated with the bot token for writes.
 * @param {import('./github-issue.js').GitHubScriptContext} options.context The actions/github-script context object.
 * @returns {Promise<number>} Number of issues closed.
 */
async function run({github, botGithub, context}) {
  const cutoff = Date.now() - LABEL_AGE_MS
  const issueLists = await Promise.all(EXPIRING_LABELS.map(label => github.paginate(github.rest.issues.listForRepo, {
    ...repoParams(context),
    state: 'open',
    labels: label,
    per_page: 100
  })))
  const issueNumbers = new Set(issueLists.flat().filter(issue => !issue.pull_request).map(issue => issue.number))

  // Process one issue at a time to avoid GitHub's secondary rate limits.
  return [...issueNumbers].reduce(async (previousClosures, issueNumber) => {
    const closed = await previousClosures
    const params = issueParams(context, issueNumber)
    const events = await github.paginate(github.rest.issues.listEvents, {...params, per_page: 100})
    const labelEvents = events
      .filter(event => event.event === 'labeled' || event.event === 'unlabeled')
      .sort((left, right) => Date.parse(right.created_at) - Date.parse(left.created_at) || right.id - left.id)

    const expiredLabels = EXPIRING_LABELS
      .map(label => labelEvents.find(event => event.label.name === label))
      .filter(event => event?.event === 'labeled' && Date.parse(event.created_at) <= cutoff)

    if (expiredLabels.length === 0) {
      return closed
    }

    // Confirm that an expired label is still present before writing.
    const {data: issue} = await github.rest.issues.get(params)
    const expiredLabel = expiredLabels.find(event => issue.labels.some(label => label.name === event.label.name))
    if (issue.state !== 'open' || !expiredLabel) {
      return closed
    }

    const body = `Closing this issue because the \`${expiredLabel.label.name}\` ` +
      'has not been addressed for at least seven days.'
    const comments = await github.paginate(github.rest.issues.listComments, {
      ...params,
      since: expiredLabel.created_at,
      per_page: 100
    })
    // A previous run may have posted the comment before the close request failed.
    const alreadyCommented = comments.some(comment =>
      comment.user?.login === 'LizardByte-bot' && comment.body === body && comment.created_at >= expiredLabel.created_at
    )
    if (!alreadyCommented) {
      await botGithub.rest.issues.createComment({...params, body})
    }

    await botGithub.rest.issues.update({...params, state: 'closed', state_reason: 'not_planned'})
    return closed + 1
  }, Promise.resolve(0))
}

module.exports = {run}
