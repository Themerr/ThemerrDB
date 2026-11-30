/**
 * @file Retry GitHub REST requests after the reported rate limit clears.
 */

const {delay} = require('./github-issue.js')

const MAX_RETRIES = 3

/**
 * Calculate the wait requested by a rate-limited response.
 *
 * @param {object} error Octokit request error.
 * @param {number} attempt Number of rate limit retries already made.
 * @returns {number|undefined} Wait in milliseconds, or undefined for other errors.
 */
function rateLimitDelay(error, attempt) {
  if (![403, 429].includes(error.status)) {
    return undefined
  }

  const headers = error.response?.headers ?? {}
  const retryAfter = Number(headers['retry-after'])
  const primaryLimitReached = headers['x-ratelimit-remaining'] === '0'
  const reset = Number(headers['x-ratelimit-reset'])

  if (primaryLimitReached && reset > 0) {
    return Math.max(1000, reset * 1000 - Date.now() + 1000, (retryAfter || 0) * 1000)
  }

  if (retryAfter >= 0) {
    return Math.max(1000, retryAfter * 1000)
  }

  if (error.status === 429 || primaryLimitReached || /rate limit/i.test(error.message)) {
    return 60000 * 2 ** attempt
  }
}

/**
 * Install rate limit handling at the HTTP request level, including for pagination.
 *
 * @param {object} github Authenticated Octokit client.
 */
function retryRateLimitedRequests(github) {
  github.hook.wrap('request', async (request, options) => {
    for (let attempt = 0; ; attempt++) {
      try {
        return await request(options) // NOSONAR javascript:S9382: Retry one rate-limited request at a time.
      } catch (error) {
        const waitMs = rateLimitDelay(error, attempt)
        if (waitMs === undefined || attempt === MAX_RETRIES) {
          throw error
        }
        console.log(`GitHub API rate limit reached. Retrying in ${Math.ceil(waitMs / 1000)} seconds`)
        await delay(waitMs) // NOSONAR javascript:S9382: Honor the rate limit before retrying.
      }
    }
  })
}

module.exports = {retryRateLimitedRequests}
