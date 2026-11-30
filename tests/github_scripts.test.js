/**
 * @file Tests for GitHub workflow helper scripts.
 */

const {
  afterEach,
  beforeEach,
  describe,
  expect,
  jest,
  test
} = require('@jest/globals')

const approvalQueue = require('../src/github-scripts/approval-queue.js')
const closeDuplicateIssues = require('../src/github-scripts/close-duplicate-issues.js')
const closeExpiredIssueLabels = require('../src/github-scripts/close-expired-issue-labels.js')
const commentCommand = require('../src/github-scripts/comment-command.js')
const githubIssue = require('../src/github-scripts/github-issue.js')
const {retryRateLimitedRequests} = require('../src/github-scripts/github-rate-limit.js')
const labelNextIssue = require('../src/github-scripts/label-next-issue.js')
const massRecheckIssues = require('../src/github-scripts/mass-re-check-issues.js')
const queueEligibleSubmission = require('../src/github-scripts/queue-eligible-submission.js')
const relabelIssue = require('../src/github-scripts/relabel-issue.js')
const updateIssueTitle = require('../src/github-scripts/update-issue-title.js')
const updateLabels = require('../src/github-scripts/update-labels.js')
const workflowRunQueue = require('../src/github-scripts/workflow-run-queue.js')

const context = {
  repo: {
    owner: 'Themerr',
    repo: 'ThemerrDB'
  },
  issue: {
    number: 7
  }
}

const apiVersionHeaders = {
  headers: {
    'X-GitHub-Api-Version': '2026-03-10'
  }
}

/**
 * Build a GitHub labels response from label names.
 *
 * @param {...string} names Label names.
 * @returns {{data: {name: string}[]}} GitHub label response.
 */
function labels(...names) {
  return {
    data: names.map(name => ({name}))
  }
}

/**
 * Replace setTimeout with an immediate callback executor.
 *
 * @returns {void}
 */
function runTimersImmediately() {
  jest.spyOn(globalThis, 'setTimeout').mockImplementation(callback => {
    callback()
    return 0
  })
}

/**
 * Build the GitHub API mocks used by authorized command tests.
 *
 * @param {string} [permission] Repository permission returned for the actor.
 * @returns {object} GitHub API mock.
 */
function commentCommandGithub(permission) {
  const github = {
    paginate: jest.fn(async () => []),
    rest: {
      issues: {
        listForRepo: jest.fn(),
        addLabels: jest.fn()
      },
      reactions: {
        createForIssueComment: jest.fn()
      }
    }
  }

  if (permission) {
    github.rest.repos = {
      getCollaboratorPermissionLevel: jest.fn(async () => ({
        data: {permission}
      }))
    }
  }

  return github
}

/**
 * Expect a successful bot-command reaction.
 *
 * @param {object} github GitHub API mock.
 * @returns {void}
 */
function expectPositiveCommandReaction(github) {
  expect(github.rest.reactions.createForIssueComment).toHaveBeenCalledWith({
    owner: 'Themerr',
    repo: 'ThemerrDB',
    ...apiVersionHeaders,
    comment_id: 123,
    content: '+1'
  })
}

/**
 * Build a `github.paginate` mock for workflow-run-queue helpers.
 *
 * Workflow-run queries are answered by status, mirroring the real REST API
 * (which filters on the `status` query parameter); job queries are answered by
 * run id. Each round serves one group from `rounds`, advancing when a status is
 * queried for a second time, so wait loops can observe blocking runs first and a
 * clear queue afterwards.
 *
 * @param {object} options Mock configuration.
 * @param {Function} options.listWorkflowRuns The listWorkflowRuns method reference.
 * @param {object[]} [options.runs] Runs to serve every round.
 * @param {object[][]} [options.rounds] Per-round run groups (overrides `runs`).
 * @param {Function} [options.listJobsForWorkflowRun] The listJobsForWorkflowRun method reference.
 * @param {Map<number, object[]>} [options.jobsByRunId] Jobs keyed by run id.
 * @returns {jest.Mock} A paginate mock implementation.
 */
function workflowRunsPaginate({
  listWorkflowRuns,
  runs = [],
  rounds = [runs],
  listJobsForWorkflowRun,
  jobsByRunId = new Map()
}) {
  let round = -1
  let queriedStatuses = new Set()

  return jest.fn(async (method, params) => {
    if (method === listWorkflowRuns) {
      if (round === -1 || queriedStatuses.has(params.status)) {
        round += 1
        queriedStatuses = new Set()
      }
      queriedStatuses.add(params.status)
      const roundRuns = rounds[Math.min(round, rounds.length - 1)]
      return roundRuns.filter(run => run.status === params.status)
    }

    expect(method).toBe(listJobsForWorkflowRun)
    return jobsByRunId.get(params.run_id)
  })
}

describe('github issue helpers', () => {
  let originalEnv

  beforeEach(() => {
    originalEnv = {...process.env}
    jest.spyOn(console, 'log').mockImplementation(() => {})
  })

  afterEach(() => {
    process.env = originalEnv
    jest.restoreAllMocks()
  })

  test('builds repository and issue parameters', () => {
    expect(githubIssue.repoParams(context)).toEqual({
      owner: 'Themerr',
      repo: 'ThemerrDB',
      ...apiVersionHeaders
    })
    expect(githubIssue.issueParams(context, '12')).toEqual({
      owner: 'Themerr',
      repo: 'ThemerrDB',
      ...apiVersionHeaders,
      issue_number: 12
    })
    expect(githubIssue.issueParams(context)).toEqual({
      owner: 'Themerr',
      repo: 'ThemerrDB',
      ...apiVersionHeaders,
      issue_number: 7
    })
  })

  test('extracts label names and waits with delay', async () => {
    runTimersImmediately()

    await githubIssue.delay(10000)

    expect(githubIssue.labelNames(labels('one', 'two'))).toEqual(['one', 'two'])
    expect(globalThis.setTimeout).toHaveBeenCalledWith(expect.any(Function), 10000)
  })

  test('removes only labels that are present', async () => {
    const removedLabels = []
    const github = {
      rest: {
        issues: {
          removeLabel: jest.fn(async params => removedLabels.push(params.name))
        }
      }
    }

    await githubIssue.removeLabelsByName({
      github,
      context,
      currentLabels: ['approve-theme'],
      labelsToRemove: ['approve-theme', 'missing']
    })

    expect(removedLabels).toEqual(['approve-theme'])
  })
})

describe('approval queue', () => {
  beforeEach(() => {
    jest.spyOn(console, 'log').mockImplementation(() => {})
  })

  afterEach(() => {
    jest.restoreAllMocks()
  })

  test('lists open issues by label', async () => {
    const listForRepo = jest.fn()
    const github = {
      paginate: jest.fn(async (method, params) => {
        expect(method).toBe(listForRepo)
        expect(params).toEqual({
          owner: 'Themerr',
          repo: 'ThemerrDB',
          ...apiVersionHeaders,
          state: 'open',
          labels: 'approve-theme',
          per_page: 100
        })
        return [{number: 1}]
      }),
      rest: {
        issues: {
          listForRepo
        }
      }
    }

    await expect(approvalQueue.listOpenIssuesWithLabel({
      github,
      context,
      label: 'approve-theme'
    })).resolves.toEqual([{number: 1}])
  })

  test('detects active approval only when another issue is active', async () => {
    const github = {
      paginate: jest.fn()
        .mockResolvedValueOnce([{number: 7}])
        .mockResolvedValueOnce([{number: 8}]),
      rest: {
        issues: {
          listForRepo: jest.fn()
        }
      }
    }

    await expect(approvalQueue.hasActiveApproval({
      github,
      context,
      issueNumber: '7'
    })).resolves.toBe(false)
    await expect(approvalQueue.hasActiveApproval({
      github,
      context,
      issueNumber: 7
    })).resolves.toBe(true)
  })

  test('adds queue and active approval labels when the queue is idle', async () => {
    const addedLabels = []
    const github = {
      paginate: jest.fn(async () => []),
      rest: {
        issues: {
          listForRepo: jest.fn(),
          addLabels: jest.fn(async params => addedLabels.push(params.labels))
        }
      }
    }

    await expect(approvalQueue.queueIssueForApproval({github, context}))
      .resolves.toEqual(['approve-queue', 'approve-theme'])
    expect(addedLabels).toEqual([['approve-queue', 'approve-theme']])
  })

  test('adds only the queue label when another approval is active', async () => {
    const addedLabels = []
    const github = {
      paginate: jest.fn(async () => [{number: 8}]),
      rest: {
        issues: {
          listForRepo: jest.fn(),
          addLabels: jest.fn(async params => addedLabels.push(params.labels))
        }
      }
    }

    await expect(approvalQueue.queueIssueForApproval({github, context}))
      .resolves.toEqual(['approve-queue'])
    expect(addedLabels).toEqual([['approve-queue']])
  })

  test('promotes the next queued issue when one exists', async () => {
    const added = []
    const github = {
      paginate: jest.fn(async () => [{number: 9}]),
      rest: {
        issues: {
          listForRepo: jest.fn(),
          addLabels: jest.fn(async params => added.push(params))
        }
      }
    }

    await expect(approvalQueue.labelNextQueuedIssue({github, context}))
      .resolves.toEqual({number: 9})
    expect(added[0]).toMatchObject({
      issue_number: 9,
      labels: ['approve-theme']
    })
  })

  test('skips the issue that just finished when promoting the next queued issue', async () => {
    const added = []
    const github = {
      paginate: jest.fn(async () => [{number: 7}, {number: 9}]),
      rest: {
        issues: {
          listForRepo: jest.fn(),
          addLabels: jest.fn(async params => added.push(params))
        }
      }
    }

    await expect(approvalQueue.labelNextQueuedIssue({github, context}))
      .resolves.toEqual({number: 9})
    expect(added[0]).toMatchObject({
      issue_number: 9,
      labels: ['approve-theme']
    })
  })

  test('does not promote a queued issue when the queue is empty', async () => {
    const github = {
      paginate: jest.fn(async () => []),
      rest: {
        issues: {
          listForRepo: jest.fn(),
          addLabels: jest.fn()
        }
      }
    }

    await expect(approvalQueue.labelNextQueuedIssue({github, context}))
      .resolves.toBeNull()
    expect(github.rest.issues.addLabels).not.toHaveBeenCalled()
  })
})

describe('workflow run queue', () => {
  let originalEnv

  beforeEach(() => {
    originalEnv = {...process.env}
    jest.spyOn(console, 'log').mockImplementation(() => {})
  })

  afterEach(() => {
    process.env = originalEnv
    jest.restoreAllMocks()
  })

  test('lists older active workflow runs', async () => {
    const listWorkflowRuns = jest.fn()
    const github = {
      paginate: workflowRunsPaginate({
        listWorkflowRuns,
        runs: [
          {id: 40, status: 'in_progress', display_title: 'approve-theme #5'},
          {id: 41, status: 'completed', display_title: 'approve-theme #6'},
          {id: 42, status: 'in_progress', display_title: 'request-theme #7'},
          {id: 43, status: 'in_progress'},
          {id: 44, status: 'queued', display_title: 'approve-theme #8'}
        ]
      }),
      rest: {
        actions: {
          listWorkflowRuns
        }
      }
    }

    await expect(workflowRunQueue.listActiveWorkflowRuns({
      github,
      context: {...context, runId: 45},
      workflowId: 'auto-update-db.yml',
      runTitlePrefix: 'approve-theme '
    })).resolves.toEqual([
      {id: 40, status: 'in_progress', display_title: 'approve-theme #5'}
    ])
    expect(github.paginate).toHaveBeenCalledWith(
      listWorkflowRuns,
      expect.objectContaining({
        workflow_id: 'auto-update-db.yml',
        status: 'in_progress',
        per_page: 100
      })
    )
    expect(github.paginate).not.toHaveBeenCalledWith(
      listWorkflowRuns,
      expect.objectContaining({status: 'queued'})
    )
  })

  test('finds blocking jobs and treats runs without jobs as pending work', async () => {
    const listWorkflowRuns = jest.fn()
    const listJobsForWorkflowRun = jest.fn()
    const jobsByRunId = new Map([
      [10, [{name: 'update', status: 'in_progress'}]],
      [11, []],
      [12, [{name: 'update', status: 'completed'}]],
      [13, [{name: 'call-jekyll-build', status: 'in_progress'}]],
      [14, [{name: 'update', status: 'in_progress'}]]
    ])
    const github = {
      paginate: workflowRunsPaginate({
        listWorkflowRuns,
        runs: [
          {id: 10, name: 'Update', run_number: 1, status: 'in_progress', display_title: 'Daily'},
          {id: 11, name: 'Update', run_number: 2, status: 'in_progress', display_title: 'Daily'},
          {id: 12, name: 'Update', run_number: 3, status: 'in_progress', display_title: 'Daily'},
          {id: 13, name: 'Update', run_number: 4, status: 'in_progress', display_title: 'Daily'},
          {id: 14, name: 'Update', run_number: 5, status: 'in_progress', display_title: 'Pull Request', event: 'pull_request'}
        ],
        listJobsForWorkflowRun,
        jobsByRunId
      }),
      rest: {
        actions: {
          listJobsForWorkflowRun,
          listWorkflowRuns
        }
      }
    }

    await expect(workflowRunQueue.findBlockingWorkflowRuns({
      github,
      context: {...context, runId: 20},
      workflowId: 'update-pages.yml',
      ignoredEvents: ['pull_request'],
      jobName: 'update'
    })).resolves.toEqual([
      {id: 10, name: 'Update', run_number: 1, status: 'in_progress', display_title: 'Daily'},
      {id: 11, name: 'Update', run_number: 2, status: 'in_progress', display_title: 'Daily'}
    ])
  })

  test('uses marker steps to identify blocking workflow runs', async () => {
    const listWorkflowRuns = jest.fn()
    const listJobsForWorkflowRun = jest.fn()
    const jobsByRunId = new Map([
      [80, [{
        name: 'auto_update_db',
        status: 'in_progress',
        steps: [{name: 'Wait for approved database updates', conclusion: 'success'}]
      }]],
      [81, [{
        name: 'auto_update_db',
        status: 'in_progress',
        steps: [{name: 'Wait for approved database updates', conclusion: 'skipped'}]
      }]],
      [82, [{
        name: 'auto_update_db',
        status: 'in_progress',
        steps: [{name: 'Checkout', conclusion: 'success'}]
      }]]
    ])
    const github = {
      paginate: workflowRunsPaginate({
        listWorkflowRuns,
        runs: [
          {id: 80, name: 'Auto Update DB', run_number: 1, status: 'in_progress'},
          {id: 81, name: 'Auto Update DB', run_number: 2, status: 'in_progress'},
          {id: 82, name: 'Auto Update DB', run_number: 3, status: 'in_progress'}
        ],
        listJobsForWorkflowRun,
        jobsByRunId
      }),
      rest: {
        actions: {
          listJobsForWorkflowRun,
          listWorkflowRuns
        }
      }
    }

    await expect(workflowRunQueue.findBlockingWorkflowRuns({
      github,
      context: {...context, runId: 90},
      workflowId: 'auto-update-db.yml',
      markerStepName: 'Wait for approved database updates'
    })).resolves.toEqual([
      {id: 80, name: 'Auto Update DB', run_number: 1, status: 'in_progress'},
      {id: 82, name: 'Auto Update DB', run_number: 3, status: 'in_progress'}
    ])
  })

  test('waits until older workflow runs finish', async () => {
    runTimersImmediately()
    const listWorkflowRuns = jest.fn()
    const github = {
      paginate: workflowRunsPaginate({
        listWorkflowRuns,
        rounds: [
          [{
            id: 30,
            name: 'Auto Update DB',
            run_number: 9,
            status: 'in_progress',
            display_title: 'approve-theme #9'
          }],
          []
        ]
      }),
      rest: {
        actions: {
          listWorkflowRuns
        }
      }
    }

    await expect(workflowRunQueue.waitForWorkflowJobs({
      github,
      context: {...context, runId: 31},
      workflowId: 'auto-update-db.yml',
      intervalMs: 5000
    })).resolves.toEqual([])
    expect(globalThis.setTimeout).toHaveBeenCalledWith(expect.any(Function), 5000)
  })

  test('waits until older named jobs finish', async () => {
    runTimersImmediately()
    const listWorkflowRuns = jest.fn()
    const listJobsForWorkflowRun = jest.fn()
    const github = {
      paginate: workflowRunsPaginate({
        listWorkflowRuns,
        rounds: [
          [{
            id: 70,
            name: 'Update',
            run_number: 13,
            status: 'in_progress',
            display_title: 'Daily'
          }],
          []
        ],
        listJobsForWorkflowRun,
        jobsByRunId: new Map([[70, [{name: 'update', status: 'queued'}]]])
      }),
      rest: {
        actions: {
          listJobsForWorkflowRun,
          listWorkflowRuns
        }
      }
    }

    await expect(workflowRunQueue.waitForWorkflowJobs({
      github,
      context: {...context, runId: 71},
      workflowId: 'update-pages.yml',
      jobName: 'update',
      intervalMs: 2500
    })).resolves.toEqual([])
    expect(globalThis.setTimeout).toHaveBeenCalledWith(expect.any(Function), 2500)
  })

  test('waits until older marker step runs finish', async () => {
    runTimersImmediately()
    const listWorkflowRuns = jest.fn()
    const listJobsForWorkflowRun = jest.fn()
    const github = {
      paginate: workflowRunsPaginate({
        listWorkflowRuns,
        rounds: [
          [{
            id: 90,
            name: 'Auto Update DB',
            run_number: 14,
            status: 'in_progress',
            display_title: '[MOVIE]: Example'
          }],
          []
        ],
        listJobsForWorkflowRun,
        jobsByRunId: new Map([[90, [{
          name: 'auto_update_db',
          status: 'in_progress',
          steps: [{name: 'Wait for approved database updates', conclusion: 'success'}]
        }]]])
      }),
      rest: {
        actions: {
          listJobsForWorkflowRun,
          listWorkflowRuns
        }
      }
    }

    await expect(workflowRunQueue.waitForWorkflowJobs({
      github,
      context: {...context, runId: 91},
      workflowId: 'auto-update-db.yml',
      markerStepName: 'Wait for approved database updates',
      intervalMs: 1000
    })).resolves.toEqual([])
    expect(globalThis.setTimeout).toHaveBeenCalledWith(expect.any(Function), 1000)
  })

  test('returns immediately when no older workflow runs are blocking', async () => {
    const listWorkflowRuns = jest.fn()
    const github = {
      paginate: jest.fn(async () => [
        {id: 50, name: 'Update', run_number: 10, status: 'completed', display_title: 'Daily'},
        {id: 52, name: 'Update', run_number: 11, status: 'in_progress', display_title: 'Daily'}
      ]),
      rest: {
        actions: {
          listWorkflowRuns
        }
      }
    }

    await expect(workflowRunQueue.waitForWorkflowJobs({
      github,
      context: {...context, runId: 51},
      workflowId: 'update-pages.yml'
    })).resolves.toEqual([])
    expect(github.paginate).toHaveBeenCalledWith(
      listWorkflowRuns,
      expect.objectContaining({workflow_id: 'update-pages.yml'})
    )
  })

  test('times out when older workflow runs keep blocking', async () => {
    jest.spyOn(Date, 'now')
      .mockReturnValueOnce(0)
      .mockReturnValueOnce(60001)
    const github = {
      paginate: jest.fn(async () => [
        {
          id: 60,
          name: 'Auto Update DB',
          run_number: 12,
          status: 'in_progress',
          display_title: 'approve-theme #12'
        }
      ]),
      rest: {
        actions: {
          listWorkflowRuns: jest.fn()
        }
      }
    }

    await expect(workflowRunQueue.waitForWorkflowJobs({
      github,
      context: {...context, runId: 61},
      workflowId: 'auto-update-db.yml',
      timeoutMs: 60000
    })).rejects.toThrow('Timed out waiting for auto-update-db.yml runs')
  })
})

describe('comment command script', () => {
  let originalEnv

  beforeEach(() => {
    originalEnv = {...process.env}
    jest.spyOn(console, 'log').mockImplementation(() => {})
  })

  afterEach(() => {
    process.env = originalEnv
    jest.restoreAllMocks()
  })

  test('normalizes comment spacing', () => {
    expect(commentCommand.normalizeComment('  @LizardByte-bot   approve  '))
      .toBe('@LizardByte-bot approve')
  })

  test('normalizes user ids without object stringification', () => {
    expect(commentCommand.normalizeUserId(' 1234 ')).toBe('1234')
    expect(commentCommand.normalizeUserId(1234)).toBe('1234')
    expect(commentCommand.normalizeUserId({user_id: 1234})).toBe('')
    expect(commentCommand.normalizeUserId(null)).toBe('')
    expect(commentCommand.normalizeUserId(undefined)).toBe('')
  })

  test('normalizes command names without object stringification', () => {
    expect(commentCommand.normalizeCommandName(' CHECK ')).toBe('check')
    expect(commentCommand.normalizeCommandName(123)).toBe('123')
    expect(commentCommand.normalizeCommandName({command: 'check'})).toBe('')
    expect(commentCommand.normalizeCommandName(null)).toBe('')
    expect(commentCommand.normalizeCommandName(undefined)).toBe('')
  })

  test('gets the actor from each supported source', () => {
    process.env.GITHUB_ACTOR = 'env-user'

    expect(commentCommand.getActor({
      actor: 'context-user',
      payload: {
        comment: {
          user: {
            login: 'comment-user'
          }
        }
      }
    })).toBe('context-user')
    expect(commentCommand.getActor({
      payload: {
        comment: {
          user: {
            login: 'comment-user'
          }
        }
      }
    })).toBe('comment-user')
    expect(commentCommand.getActor({payload: {}})).toBe('env-user')

    delete process.env.GITHUB_ACTOR

    expect(commentCommand.getActor({payload: {}})).toBe('')
  })

  test('parses bot mention and slash commands', () => {
    expect(commentCommand.parseCommandComment('@LizardByte-bot approve')).toEqual({
      command: 'approve',
      args: ['@LizardByte-bot', 'approve']
    })
    expect(commentCommand.parseCommandComment('/question Can you fix this theme?')).toEqual({
      command: 'question',
      args: ['/question', 'Can', 'you', 'fix', 'this', 'theme?']
    })
    expect(commentCommand.parseCommandComment('plain comment')).toEqual({
      command: '',
      args: []
    })
  })

  test('ignores comments that are not bot commands', async () => {
    process.env.COMMENT_BODY = 'plain comment'
    process.env.COMMENT_ID = '123'
    process.env.ISSUE_BODY = 'https://youtu.be/old'
    process.env.YT_REGEX = String.raw`youtu\.be`
    const github = {
      rest: {
        issues: {
          addLabels: jest.fn()
        },
        reactions: {
          createForIssueComment: jest.fn()
        }
      }
    }

    await commentCommand.run({github, context})

    expect(github.rest.issues.addLabels).not.toHaveBeenCalled()
    expect(github.rest.reactions.createForIssueComment).not.toHaveBeenCalled()
  })

  test('does not react when the bot command is unknown', async () => {
    process.env.COMMENT_BODY = '@LizardByte-bot unknown'
    process.env.COMMENT_ID = '123'
    process.env.ISSUE_BODY = 'https://youtu.be/old'
    process.env.YT_REGEX = String.raw`youtu\.be`
    const github = {
      rest: {
        reactions: {
          createForIssueComment: jest.fn()
        }
      }
    }

    await commentCommand.run({github, context})

    expect(github.rest.reactions.createForIssueComment).not.toHaveBeenCalled()
  })

  test('loads trusted command users from configured allowlists', () => {
    expect(commentCommand.loadTrustedCommandUsers({
      trustedUsersFile: 'auto_approved_users.json'
    }).get('42013603')).toEqual(new Set(['*']))

    expect(commentCommand.loadTrustedCommandUsers({
      trustedUsersFile: 'tests/fixtures/trusted-command-users.json'
    })).toEqual(new Map([
      ['2222', new Set(['edit'])],
      ['3333', new Set(['*'])]
    ]))
  })

  test('fails closed when trusted command users cannot be loaded', () => {
    expect(commentCommand.loadTrustedCommandUsers({
      trustedUsersFile: 'missing-command-users.json'
    })).toEqual(new Map())
    expect(commentCommand.loadTrustedCommandUsers({
      trustedUsersFile: 'package.json'
    })).toEqual(new Map())
    expect(commentCommand.loadTrustedCommandUsers({
      trustedUsersFile: '../auto_approved_users.json'
    })).toEqual(new Map())
  })

  test('allows configured users to run selected commands', async () => {
    const github = {}
    const trustedCommandUsers = new Map([
      ['1111', new Set(['approve'])],
      ['2222', new Set(['*'])]
    ])

    const cases = [
      ['1111', 'approve', true],
      ['1111', 'edit', false],
      ['2222', 'approve', true],
      ['1111', 'question', false],
      ['1111', 'check', false]
    ]
    for (const [commentAuthorId, command, expected] of cases) {
      await expect(commentCommand.canRunCommand({
        github,
        context,
        command,
        actor: '',
        commentAuthorId,
        issueAuthorId: '9999',
        trustedCommandUsers
      })).resolves.toBe(expected)
    }
  })

  test('allows issue authors to run edit commands only', () => {
    expect(commentCommand.issueAuthorCanRunCommand({
      command: 'edit',
      commentAuthorId: 1234,
      issueAuthorId: '1234'
    })).toBe(true)
    expect(commentCommand.issueAuthorCanRunCommand({
      command: 'approve',
      commentAuthorId: '1234',
      issueAuthorId: '1234'
    })).toBe(false)
    expect(commentCommand.issueAuthorCanRunCommand({
      command: 'question',
      commentAuthorId: '1234',
      issueAuthorId: '1234'
    })).toBe(false)
    expect(commentCommand.issueAuthorCanRunCommand({
      command: 'check',
      commentAuthorId: '1234',
      issueAuthorId: '1234'
    })).toBe(false)
    expect(commentCommand.issueAuthorCanRunCommand({
      command: 'edit',
      commentAuthorId: '',
      issueAuthorId: ''
    })).toBe(false)
  })

  test('allows repository admins to run commands', async () => {
    process.env.COMMENT_BODY = '@LizardByte-bot approve'
    process.env.COMMENT_ID = '123'
    process.env.COMMENT_AUTHOR_ID = '9999'
    process.env.GITHUB_ACTOR = 'repo-admin'
    process.env.ISSUE_AUTHOR_ID = '8888'
    process.env.ISSUE_BODY = 'https://youtu.be/old'
    process.env.YT_REGEX = String.raw`youtu\.be`
    const github = commentCommandGithub('admin')

    await commentCommand.run({github, context})

    expect(github.rest.issues.addLabels).toHaveBeenCalledWith(expect.objectContaining({
      issue_number: 7,
      labels: ['approve-queue', 'approve-theme']
    }))
    expectPositiveCommandReaction(github)
  })

  test('blocks commands from unauthorized commenters', async () => {
    process.env.COMMENT_BODY = '@LizardByte-bot approve'
    process.env.COMMENT_ID = '123'
    process.env.COMMENT_AUTHOR_ID = '9999'
    process.env.GITHUB_ACTOR = 'outside-user'
    process.env.ISSUE_AUTHOR_ID = '8888'
    process.env.ISSUE_BODY = 'https://youtu.be/old'
    process.env.YT_REGEX = String.raw`youtu\.be`
    const github = commentCommandGithub('write')

    await commentCommand.run({github, context})

    expect(github.rest.issues.addLabels).not.toHaveBeenCalled()
    expect(github.rest.reactions.createForIssueComment).not.toHaveBeenCalled()
  })

  test('fails closed when repository admin lookup fails', async () => {
    const github = {
      rest: {
        repos: {
          getCollaboratorPermissionLevel: jest.fn(async () => {
            throw new Error('not found')
          })
        }
      }
    }

    await expect(commentCommand.actorIsRepositoryAdmin({
      github,
      context,
      actor: 'outside-user'
    })).resolves.toBe(false)
  })

  test('runs commands from trusted wildcard users', async () => {
    process.env.COMMENT_BODY = '@LizardByte-bot approve'
    process.env.COMMENT_ID = '123'
    process.env.COMMENT_AUTHOR_ID = '42013603'
    process.env.GITHUB_ACTOR = 'trusted-user'
    process.env.ISSUE_AUTHOR_ID = '8888'
    process.env.ISSUE_BODY = 'https://youtu.be/old'
    process.env.YT_REGEX = String.raw`youtu\.be`
    const github = commentCommandGithub()

    await commentCommand.run({github, context})

    expect(github.rest.issues.addLabels).toHaveBeenCalledWith(expect.objectContaining({
      labels: ['approve-queue', 'approve-theme']
    }))
    expect(github.rest.reactions.createForIssueComment).toHaveBeenCalled()
  })

  test('runs check commands by re-applying the request label', async () => {
    runTimersImmediately()
    const removedLabels = []
    process.env.COMMENT_BODY = '@LizardByte-bot check'
    process.env.COMMENT_ID = '123'
    process.env.COMMENT_AUTHOR_ID = '42013603'
    process.env.GITHUB_ACTOR = 'trusted-user'
    process.env.ISSUE_AUTHOR_ID = '8888'
    process.env.ISSUE_BODY = 'https://youtu.be/old'
    process.env.YT_REGEX = String.raw`youtu\.be`
    const github = {
      rest: {
        issues: {
          listLabelsOnIssue: jest.fn(async () => labels('request-theme', 'question')),
          removeLabel: jest.fn(async params => removedLabels.push(params.name)),
          addLabels: jest.fn()
        },
        reactions: {
          createForIssueComment: jest.fn()
        }
      }
    }

    await commentCommand.run({github, context})

    expect(removedLabels).toEqual(['request-theme'])
    expect(github.rest.issues.addLabels).toHaveBeenCalledWith({
      owner: 'Themerr',
      repo: 'ThemerrDB',
      ...apiVersionHeaders,
      issue_number: 7,
      labels: ['request-theme']
    })
    expectPositiveCommandReaction(github)
  })

  test('runs question commands from trusted wildcard users', async () => {
    process.env.COMMENT_BODY = '/question Can you fix this theme?'
    process.env.COMMENT_ID = '123'
    process.env.COMMENT_AUTHOR_ID = '42013603'
    process.env.GITHUB_ACTOR = 'trusted-user'
    process.env.ISSUE_AUTHOR_ID = '8888'
    process.env.ISSUE_BODY = 'https://youtu.be/old'
    process.env.YT_REGEX = String.raw`youtu\.be`
    const github = {
      rest: {
        issues: {
          addLabels: jest.fn()
        },
        reactions: {
          createForIssueComment: jest.fn()
        }
      }
    }

    await commentCommand.run({github, context})

    expect(github.rest.issues.addLabels).toHaveBeenCalledWith({
      owner: 'Themerr',
      repo: 'ThemerrDB',
      ...apiVersionHeaders,
      issue_number: 7,
      labels: ['question']
    })
    expectPositiveCommandReaction(github)
  })

  test('skips edit updates when no YouTube URL is present', async () => {
    const github = {
      rest: {
        issues: {
          update: jest.fn()
        }
      }
    }

    await commentCommand.editThemeRequest({
      github,
      context,
      issueBody: 'no link',
      youtubeRegex: /youtu\.be/gim,
      replacementUrl: 'https://youtu.be/new'
    })

    expect(github.rest.issues.update).not.toHaveBeenCalled()
  })

  test('skips edit updates when the replacement does not change the body', async () => {
    const github = {
      rest: {
        issues: {
          update: jest.fn()
        }
      }
    }

    await commentCommand.editThemeRequest({
      github,
      context,
      issueBody: 'https://youtu.be/old',
      youtubeRegex: /https:\/\/youtu\.be\/old/gim,
      replacementUrl: 'https://youtu.be/old'
    })

    expect(github.rest.issues.update).not.toHaveBeenCalled()
  })

  test('edits theme requests and re-applies the request label', async () => {
    runTimersImmediately()
    const removedLabels = []
    const github = {
      rest: {
        issues: {
          update: jest.fn(),
          listLabelsOnIssue: jest.fn(async () => labels(
            'approve-theme',
            'approve-queue',
            'request-theme'
          )),
          removeLabel: jest.fn(async params => removedLabels.push(params.name)),
          addLabels: jest.fn()
        }
      }
    }

    await commentCommand.editThemeRequest({
      github,
      context,
      issueBody: 'https://youtu.be/old',
      youtubeRegex: /https:\/\/youtu\.be\/old/gim,
      replacementUrl: 'https://youtu.be/new'
    })

    expect(github.rest.issues.update).toHaveBeenCalledWith(expect.objectContaining({
      issue_number: 7,
      body: 'https://youtu.be/new'
    }))
    expect(removedLabels).toEqual(['approve-theme', 'approve-queue', 'request-theme'])
    expect(github.rest.issues.addLabels).toHaveBeenCalledWith(expect.objectContaining({
      labels: ['request-theme']
    }))
  })

  test('runs edit commands from environment values', async () => {
    runTimersImmediately()
    process.env.COMMENT_BODY = '@LizardByte-bot edit https://youtu.be/new'
    process.env.COMMENT_ID = '123'
    process.env.COMMENT_AUTHOR_ID = '1234'
    process.env.ISSUE_AUTHOR_ID = '1234'
    process.env.ISSUE_BODY = 'https://youtu.be/old'
    process.env.YT_REGEX = String.raw`https:\/\/youtu\.be\/old`
    const github = {
      rest: {
        issues: {
          update: jest.fn(),
          listLabelsOnIssue: jest.fn(async () => labels()),
          removeLabel: jest.fn(),
          addLabels: jest.fn()
        },
        reactions: {
          createForIssueComment: jest.fn()
        }
      }
    }

    await commentCommand.run({github, context})

    expect(github.rest.issues.update).toHaveBeenCalledWith(expect.objectContaining({
      body: 'https://youtu.be/new'
    }))
    expect(github.rest.reactions.createForIssueComment).toHaveBeenCalled()
  })
})

describe('relabel issue script', () => {
  beforeEach(() => {
    jest.spyOn(console, 'log').mockImplementation(() => {})
    runTimersImmediately()
  })

  afterEach(() => {
    jest.restoreAllMocks()
  })

  test('removes transient labels and restores request-theme when present', async () => {
    const removedLabels = []
    const github = {
      rest: {
        issues: {
          listLabelsOnIssue: jest.fn(async () => labels(
            'approve-theme',
            'approve-queue',
            'question',
            'request-theme'
          )),
          removeLabel: jest.fn(async params => removedLabels.push(params.name)),
          addLabels: jest.fn()
        }
      }
    }

    await relabelIssue.run({github, context})

    expect(removedLabels).toEqual([
      'approve-theme',
      'approve-queue',
      'question',
      'request-theme'
    ])
    expect(github.rest.issues.addLabels).toHaveBeenCalledWith(expect.objectContaining({
      labels: ['edited', 'request-theme']
    }))
  })

  test('adds only edited when request-theme was absent', async () => {
    const github = {
      rest: {
        issues: {
          listLabelsOnIssue: jest.fn(async () => labels()),
          removeLabel: jest.fn(),
          addLabels: jest.fn()
        }
      }
    }

    await relabelIssue.run({github, context})

    expect(github.rest.issues.removeLabel).not.toHaveBeenCalled()
    expect(github.rest.issues.addLabels).toHaveBeenCalledWith(expect.objectContaining({
      labels: ['edited']
    }))
  })
})

describe('update labels script', () => {
  let originalEnv

  beforeEach(() => {
    originalEnv = {...process.env}
    jest.spyOn(console, 'log').mockImplementation(() => {})
  })

  afterEach(() => {
    process.env = originalEnv
    jest.restoreAllMocks()
  })

  test('sets label state in place', () => {
    const currentLabels = ['existing']

    updateLabels.setLabelState(currentLabels, 'new', true)
    updateLabels.setLabelState(currentLabels, 'new', true)
    updateLabels.setLabelState(currentLabels, 'existing', false)
    updateLabels.setLabelState(currentLabels, 'missing', false)

    expect(currentLabels).toEqual(['new'])
  })

  test('adds duplicate and removes queue while continuing approval', async () => {
    process.env.EXCEPTION = 'false'
    process.env.DUPLICATE = 'true'
    const github = {
      rest: {
        issues: {
          listLabelsOnIssue: jest.fn(async () => labels('approve-theme', 'approve-queue')),
          setLabels: jest.fn()
        }
      }
    }

    await expect(updateLabels.run({github, context})).resolves.toBe('true')
    expect(github.rest.issues.setLabels).toHaveBeenCalledWith(expect.objectContaining({
      labels: ['approve-theme', 'duplicate']
    }))
  })

  test('removes resolved duplicate and approval label when an exception exists', async () => {
    process.env.EXCEPTION = 'true'
    process.env.DUPLICATE = 'false'
    const github = {
      rest: {
        issues: {
          listLabelsOnIssue: jest.fn(async () => labels(
            'exception',
            'duplicate',
            'approve-theme',
            'approve-queue'
          )),
          setLabels: jest.fn()
        }
      }
    }

    await expect(updateLabels.run({github, context})).resolves.toBeUndefined()
    expect(github.rest.issues.setLabels).toHaveBeenCalledWith(expect.objectContaining({
      labels: ['exception']
    }))
  })

  test('adds anime when item metadata matched', async () => {
    process.env.ANIME = 'true'
    process.env.EXCEPTION = 'false'
    process.env.DUPLICATE = 'false'
    const github = {
      rest: {
        issues: {
          listLabelsOnIssue: jest.fn(async () => labels('request-theme')),
          setLabels: jest.fn()
        }
      }
    }

    await expect(updateLabels.run({github, context})).resolves.toBeUndefined()
    expect(github.rest.issues.setLabels).toHaveBeenCalledWith(expect.objectContaining({
      labels: ['request-theme', 'anime']
    }))
  })

  test('refreshes metadata labels while preserving workflow and manual labels', async () => {
    const metadata = ['type:TV SHOW', 'country:CA', 'country:US', 'rating:9']
    process.env.METADATA_LABELS = JSON.stringify(metadata)
    const github = {
      rest: {
        issues: {
          listLabelsOnIssue: jest.fn(async () => labels(
            'request-theme', 'custom', 'type:MOVIE', 'country:GB', 'country:US', 'rating:7'
          )),
          getLabel: jest.fn(async ({name}) => {
            if (name === 'country:CA') {
              throw Object.assign(new Error('Missing label'), {status: 404})
            }
          }),
          createLabel: jest.fn(),
          setLabels: jest.fn()
        }
      }
    }

    await updateLabels.run({github, context})

    expect(github.rest.issues.getLabel).toHaveBeenCalledTimes(3)
    expect(github.rest.issues.createLabel).toHaveBeenCalledTimes(1)
    expect(github.rest.issues.createLabel).toHaveBeenCalledWith(expect.objectContaining({
      name: 'country:CA',
      color: '0e8a16'
    }))
    expect(github.rest.issues.setLabels).toHaveBeenCalledWith(expect.objectContaining({
      labels: ['request-theme', 'custom', ...metadata]
    }))
  })

  test('reuses a repository label created by a concurrent run', async () => {
    process.env.METADATA_LABELS = '["type:MOVIE"]'
    const github = {
      rest: {
        issues: {
          listLabelsOnIssue: jest.fn(async () => labels()),
          getLabel: jest.fn()
            .mockRejectedValueOnce(Object.assign(new Error('Missing label'), {status: 404}))
            .mockResolvedValueOnce({}),
          createLabel: jest.fn().mockRejectedValueOnce(Object.assign(new Error('Already exists'), {status: 422})),
          setLabels: jest.fn()
        }
      }
    }

    await updateLabels.run({github, context})

    expect(github.rest.issues.getLabel).toHaveBeenCalledTimes(2)
    expect(github.rest.issues.setLabels).toHaveBeenCalledWith(expect.objectContaining({labels: ['type:MOVIE']}))
  })

  test.each([['getLabel', 403], ['createLabel', 500]])('propagates %s errors with status %s', async (method, status) => {
    process.env.METADATA_LABELS = '["type:MOVIE"]'
    const error = Object.assign(new Error('GitHub request failed'), {status})
    const issues = {
      listLabelsOnIssue: jest.fn(async () => labels()),
      getLabel: jest.fn().mockRejectedValueOnce(Object.assign(new Error('Missing label'), {status: 404})),
      createLabel: jest.fn(),
      setLabels: jest.fn()
    }
    issues[method] = jest.fn().mockRejectedValueOnce(error)

    await expect(updateLabels.run({github: {rest: {issues}}, context})).rejects.toBe(error)
    expect(issues.setLabels).not.toHaveBeenCalled()
  })

  test('keeps existing metadata labels when the updater generates no label artifact', async () => {
    delete process.env.METADATA_LABELS
    process.env.EXCEPTION = 'true'
    const github = {
      rest: {
        issues: {
          listLabelsOnIssue: jest.fn(async () => labels('request-theme', 'country:US', 'rating:9')),
          setLabels: jest.fn()
        }
      }
    }

    await updateLabels.run({github, context})

    expect(github.rest.issues.setLabels).toHaveBeenCalledWith(expect.objectContaining({
      labels: ['request-theme', 'country:US', 'rating:9', 'exception']
    }))
  })

  test('removes approval label when auto-close is active', async () => {
    process.env.AUTO_CLOSE = 'true'
    process.env.EXCEPTION = 'false'
    process.env.DUPLICATE = 'true'
    const github = {
      rest: {
        issues: {
          listLabelsOnIssue: jest.fn(async () => labels('approve-theme', 'approve-queue')),
          setLabels: jest.fn()
        }
      }
    }

    await expect(updateLabels.run({github, context})).resolves.toBeUndefined()
    expect(github.rest.issues.setLabels).toHaveBeenCalledWith(expect.objectContaining({
      labels: ['duplicate']
    }))
  })

  test('returns undefined when approval is not active', async () => {
    process.env.EXCEPTION = 'false'
    process.env.DUPLICATE = 'false'
    const github = {
      rest: {
        issues: {
          listLabelsOnIssue: jest.fn(async () => labels('approve-queue')),
          setLabels: jest.fn()
        }
      }
    }

    await expect(updateLabels.run({github, context})).resolves.toBeUndefined()
    expect(github.rest.issues.setLabels).toHaveBeenCalledWith(expect.objectContaining({
      labels: []
    }))
  })
})

describe('close duplicate issues script', () => {
  /**
   * Build an issue returned by the repository issue listing endpoint.
   *
   * @param {number} number Issue number.
   * @param {string} title Issue title.
   * @returns {object} Issue API response fixture.
   */
  function issue(number, title) {
    return {
      number,
      title,
      html_url: `https://github.com/Themerr/ThemerrDB/issues/${number}`
    }
  }

  /**
   * Build the GitHub client used by duplicate issue tests.
   *
   * @param {object[]} issues Issues returned by pagination.
   * @returns {object} Mock GitHub client.
   */
  function githubClient(issues) {
    return {
      paginate: jest.fn(async () => issues),
      rest: {
        issues: {
          listForRepo: jest.fn(),
          addLabels: jest.fn(),
          createComment: jest.fn(),
          update: jest.fn()
        }
      }
    }
  }

  test('closes the current issue as a duplicate of the oldest matching request', async () => {
    const canonical = issue(3, '[MOVIE]: GoldenEye (1995)')
    const duplicate = issue(7, '[MOVIE]: GoldenEye (1995)')
    const github = githubClient([canonical, duplicate])

    await expect(closeDuplicateIssues.run({github, context})).resolves.toBe('true')

    expect(github.paginate).toHaveBeenCalledWith(github.rest.issues.listForRepo, {
      owner: 'Themerr',
      repo: 'ThemerrDB',
      ...apiVersionHeaders,
      state: 'open',
      labels: 'request-theme',
      sort: 'created',
      direction: 'asc',
      per_page: 100
    })
    expect(github.rest.issues.addLabels).toHaveBeenCalledWith({
      owner: 'Themerr',
      repo: 'ThemerrDB',
      ...apiVersionHeaders,
      issue_number: 7,
      labels: ['duplicate']
    })
    expect(github.rest.issues.createComment).toHaveBeenCalledWith({
      owner: 'Themerr',
      repo: 'ThemerrDB',
      ...apiVersionHeaders,
      issue_number: 7,
      body: 'This theme request duplicates ' +
        '[#3](https://github.com/Themerr/ThemerrDB/issues/3), ' +
        'so it is being closed as not planned.\n\n' +
        'Please leave any feedback on that issue and/or add a 👍 reaction to it to express your interest.'
    })
    expect(github.rest.issues.update).toHaveBeenCalledWith({
      owner: 'Themerr',
      repo: 'ThemerrDB',
      ...apiVersionHeaders,
      issue_number: 7,
      state: 'closed',
      state_reason: 'not_planned'
    })
  })

  test('leaves the current issue open when it is the oldest matching request', async () => {
    const github = githubClient([
      issue(7, '[GAME]: GoldenEye 007 (1997)'),
      issue(9, '[GAME]: GoldenEye 007 (1997)')
    ])

    await expect(closeDuplicateIssues.run({github, context})).resolves.toBe('false')

    expect(github.rest.issues.addLabels).not.toHaveBeenCalled()
    expect(github.rest.issues.createComment).not.toHaveBeenCalled()
    expect(github.rest.issues.update).not.toHaveBeenCalled()
  })

  test('backfills all duplicate groups and ignores unnormalized titles and pull requests', async () => {
    const canonicalMovie = issue(2, '[MOVIE]: GoldenEye (1995)')
    const duplicateMovie = issue(5, '[MOVIE]: GoldenEye (1995)')
    const secondDuplicateMovie = issue(6, '[MOVIE]: GoldenEye (1995)')
    const canonicalGame = issue(8, '[GAME]: GoldenEye 007 (1997)')
    const duplicateGame = issue(10, '[GAME]: GoldenEye 007 (1997)')
    const pullRequest = {
      ...issue(12, '[MOVIE]: GoldenEye (1995)'),
      pull_request: {}
    }
    const github = githubClient([
      canonicalMovie,
      duplicateMovie,
      secondDuplicateMovie,
      canonicalGame,
      issue(9, '[THEME]: GoldenEye'),
      duplicateGame,
      issue(11, '[THEME]: GoldenEye'),
      pullRequest
    ])

    await expect(closeDuplicateIssues.closeExistingDuplicates({github, context})).resolves.toBe(3)

    expect(github.rest.issues.update.mock.calls.map(call => call[0].issue_number)).toEqual([5, 6, 10])
    expect(github.rest.issues.createComment).toHaveBeenCalledTimes(3)
    expect(github.rest.issues.addLabels).toHaveBeenCalledTimes(3)
  })
})

describe('close expired issue labels script', () => {
  const now = '2026-11-29T12:00:00Z'
  const cutoff = '2026-11-22T12:00:00Z'
  const recent = '2026-11-22T12:00:01Z'
  const old = '2026-11-21T12:00:00Z'
  let github
  let botGithub
  let issues
  let botIssues

  beforeEach(() => {
    jest.useFakeTimers({now: new Date(now)})
    issues = {
      listForRepo: jest.fn(),
      listEvents: jest.fn(),
      listComments: jest.fn().mockResolvedValue([]),
      get: jest.fn()
    }
    botIssues = {
      createComment: jest.fn(),
      update: jest.fn()
    }
    github = {paginate: jest.fn((method, params) => method(params)), rest: {issues}}
    botGithub = {rest: {issues: botIssues}}
  })

  afterEach(() => {
    jest.useRealTimers()
  })

  test('uses the bot client to comment and close once when either label reaches seven days', async () => {
    issues.listForRepo
      .mockResolvedValueOnce([{number: 7}, {number: 8, pull_request: {}}])
      .mockResolvedValueOnce([{number: 7}])
    issues.listEvents.mockResolvedValue([
      {id: 2, event: 'labeled', label: {name: 'question'}, created_at: recent},
      {id: 1, event: 'labeled', label: {name: 'exception'}, created_at: cutoff},
      {id: 3, event: 'renamed', created_at: now}
    ])
    issues.get.mockResolvedValue({
      data: {state: 'open', labels: labels('question', 'exception').data, comments: 5, updated_at: now}
    })

    const params = {owner: 'Themerr', repo: 'ThemerrDB', ...apiVersionHeaders}
    await expect(closeExpiredIssueLabels.run({github, botGithub, context: {repo: context.repo}})).resolves.toBe(1)
    expect(issues.listForRepo.mock.calls).toEqual([
      [{...params, state: 'open', labels: 'question', per_page: 100}],
      [{...params, state: 'open', labels: 'exception', per_page: 100}]
    ])
    expect(issues.listEvents.mock.calls).toEqual([[{...params, issue_number: 7, per_page: 100}]])
    expect(issues.listComments.mock.calls).toEqual([[{...params, issue_number: 7, since: cutoff, per_page: 100}]])
    expect(botIssues.createComment.mock.calls).toEqual([[{
      ...params,
      issue_number: 7,
      body: 'Closing this issue because the `exception` has not been addressed for at least seven days.'
    }]])
    expect(botIssues.update.mock.calls).toEqual([[{
      ...params,
      issue_number: 7,
      state: 'closed',
      state_reason: 'not_planned'
    }]])
    expect(botIssues.createComment.mock.invocationCallOrder[0]).toBeLessThan(
      botIssues.update.mock.invocationCallOrder[0]
    )
  })

  test('starts a fresh seven-day period when a label is reapplied', async () => {
    issues.listForRepo.mockResolvedValueOnce([{number: 7}]).mockResolvedValueOnce([])
    issues.listEvents.mockResolvedValue([
      {id: 1, event: 'labeled', label: {name: 'question'}, created_at: old},
      {id: 3, event: 'labeled', label: {name: 'question'}, created_at: recent},
      {id: 2, event: 'unlabeled', label: {name: 'question'}, created_at: recent}
    ])

    await expect(closeExpiredIssueLabels.run({github, botGithub, context})).resolves.toBe(0)
    expect(issues.get).not.toHaveBeenCalled()

    jest.setSystemTime(new Date('2026-11-29T12:00:01Z'))
    issues.listForRepo.mockResolvedValueOnce([{number: 7}]).mockResolvedValueOnce([])
    issues.get.mockResolvedValue({data: {state: 'open', labels: labels('question').data}})

    await expect(closeExpiredIssueLabels.run({github, botGithub, context})).resolves.toBe(1)
    expect(botIssues.update).toHaveBeenCalledTimes(1)
  })

  test('skips removed labels and issues closed or relabeled during the scan', async () => {
    issues.listForRepo.mockResolvedValueOnce([{number: 7}, {number: 8}, {number: 9}]).mockResolvedValueOnce([])
    const questionAdded = {id: 1, event: 'labeled', label: {name: 'question'}, created_at: old}
    issues.listEvents
      .mockResolvedValueOnce([questionAdded, {id: 2, event: 'unlabeled', label: {name: 'question'}, created_at: now}])
      .mockResolvedValue([questionAdded])
    issues.get
      .mockResolvedValueOnce({data: {state: 'closed', labels: labels('question').data}})
      .mockResolvedValueOnce({data: {state: 'open', labels: labels('exception').data}})

    await expect(closeExpiredIssueLabels.run({github, botGithub, context})).resolves.toBe(0)
    expect(issues.get.mock.calls.map(([params]) => params.issue_number)).toEqual([8, 9])
    expect(botIssues.createComment).not.toHaveBeenCalled()
    expect(botIssues.update).not.toHaveBeenCalled()
  })

  test('retries a failed close without repeating the bot comment for the current label assignment', async () => {
    const body = 'Closing this issue because the `question` has not been addressed for at least seven days.'
    const user = {login: 'LizardByte-bot'}
    const previousComments = [
      {user: null, body, created_at: now},
      {user, body: 'Other bot comment', created_at: now},
      {user, body, created_at: old}
    ]
    issues.listForRepo.mockImplementation(({labels}) => labels === 'question' ? [{number: 7}] : [])
    issues.listEvents.mockResolvedValue([{id: 1, event: 'labeled', label: {name: 'question'}, created_at: cutoff}])
    issues.get.mockResolvedValue({data: {state: 'open', labels: labels('question').data}})
    issues.listComments.mockResolvedValueOnce(previousComments).mockResolvedValueOnce([
      ...previousComments,
      {user, body, created_at: now}
    ])
    botIssues.update.mockRejectedValueOnce(new Error('Close failed'))

    await expect(closeExpiredIssueLabels.run({github, botGithub, context})).rejects.toThrow('Close failed')
    await expect(closeExpiredIssueLabels.run({github, botGithub, context})).resolves.toBe(1)
    expect(botIssues.createComment).toHaveBeenCalledTimes(1)
    expect(botIssues.update).toHaveBeenCalledTimes(2)
  })
})

describe('GitHub API rate limit handling', () => {
  let runRequest

  beforeEach(() => {
    runTimersImmediately()
    jest.spyOn(Date, 'now').mockReturnValue(100000)
    jest.spyOn(console, 'log').mockImplementation(() => {})
    const wrap = jest.fn()
    retryRateLimitedRequests({hook: {wrap}})
    expect(wrap).toHaveBeenCalledWith('request', expect.any(Function))
    runRequest = wrap.mock.calls[0][1]
  })

  afterEach(() => jest.restoreAllMocks())

  test.each([
    [{status: 403, response: {headers: {'x-ratelimit-remaining': '0', 'x-ratelimit-reset': '110'}}}, 11000],
    [{status: 403, response: {headers: {
      'x-ratelimit-remaining': '0', 'x-ratelimit-reset': '110', 'retry-after': '15'
    }}}, 15000],
    [{status: 429, response: {headers: {'retry-after': '5'}}}, 5000],
    [{status: 429}, 60000],
    [{status: 403, response: {headers: {'x-ratelimit-remaining': '0'}}}, 60000],
    [{status: 403, message: 'Secondary rate limit'}, 60000]
  ])('waits before retrying a rate-limited response %#', async (error, waitMs) => {
    const request = jest.fn().mockRejectedValueOnce(error).mockResolvedValueOnce('success')
    const options = {method: 'POST'}

    await expect(runRequest(request, options)).resolves.toBe('success')
    expect(request.mock.calls).toEqual([[options], [options]])
    expect(globalThis.setTimeout).toHaveBeenCalledWith(expect.any(Function), waitMs)
  })

  test.each([403, 500])('does not retry other HTTP %i errors', async status => {
    const error = {status, message: 'Request failed'}
    const request = jest.fn().mockRejectedValue(error)

    await expect(runRequest(request, {})).rejects.toBe(error)
    expect(request).toHaveBeenCalledTimes(1)
    expect(globalThis.setTimeout).not.toHaveBeenCalled()
  })

  test('backs off and stops after three retries', async () => {
    const error = {status: 429}
    const request = jest.fn().mockRejectedValue(error)

    await expect(runRequest(request, {})).rejects.toBe(error)
    expect(request).toHaveBeenCalledTimes(4)
    expect(globalThis.setTimeout.mock.calls.map(([, ms]) => ms)).toEqual([60000, 120000, 240000])
  })
})

describe('mass re-check issues script', () => {
  let github
  let botGithub
  let now
  const ref = 'master'

  /** Build a completed workflow run with a known attempt. */
  function run(id, conclusion = 'success', runAttempt = 1) {
    return {id, status: 'completed', conclusion, run_attempt: runAttempt, html_url: `https://example.com/runs/${id}`}
  }

  /** Build the bot's current core rate limit response. */
  function budget(remaining, reset = 0) {
    return {data: {resources: {core: {limit: 5000, remaining, reset}}}}
  }

  beforeEach(() => {
    now = 100000
    jest.spyOn(Date, 'now').mockImplementation(() => now)
    jest.spyOn(console, 'log').mockImplementation(() => {})
    jest.spyOn(globalThis, 'setTimeout').mockImplementation((callback, ms) => {
      now += ms
      callback()
      return 0
    })
    github = {
      hook: {wrap: jest.fn()},
      paginate: jest.fn(),
      rest: {
        issues: {get: jest.fn(), listForRepo: jest.fn()},
        actions: {
          createWorkflowDispatch: jest.fn(async ({inputs}) => ({
            data: {workflow_run_id: Number(inputs.issue_number)}
          })),
          listWorkflowRuns: jest.fn(),
          reRunWorkflowFailedJobs: jest.fn()
        }
      }
    }
    botGithub = {
      hook: {wrap: jest.fn()},
      rest: {rateLimit: {get: jest.fn().mockResolvedValue(budget(5000))}}
    }
  })

  afterEach(() => jest.restoreAllMocks())

  test('dispatches only open theme requests outside approval in batches of ten', async () => {
    const eligible = Array.from({length: 11}, (_, index) => ({
      number: index + 1,
      labels: [{name: 'request-theme'}]
    }))
    const firstBatch = eligible.slice(0, 10).map(issue => run(issue.number))
    github.paginate.mockResolvedValueOnce([
      ...eligible,
      {number: 12, labels: [{name: 'approve-theme'}]},
      {number: 13, labels: ['approve-queue']},
      {number: 14, labels: [], pull_request: {}}
    ]).mockResolvedValueOnce([
      ...firstBatch.slice(0, 9), {...run(10), status: 'queued'}, run(15)
    ]).mockResolvedValueOnce(firstBatch).mockResolvedValueOnce([run(11)])

    await expect(massRecheckIssues.recheckThemeRequests({github, botGithub, context, ref})).resolves.toBe(11)

    const repo = {owner: 'Themerr', repo: 'ThemerrDB', ...apiVersionHeaders}
    expect(github.paginate).toHaveBeenNthCalledWith(1, github.rest.issues.listForRepo, {
      ...repo, state: 'open', labels: 'request-theme', per_page: 100
    })
    expect(github.rest.actions.createWorkflowDispatch.mock.calls).toEqual(eligible.map(issue => [{
      ...repo, workflow_id: 'auto-update-db.yml', ref, inputs: {issue_number: String(issue.number)}
    }]))
    expect(github.paginate.mock.invocationCallOrder[2])
      .toBeLessThan(github.rest.actions.createWorkflowDispatch.mock.invocationCallOrder[10])
    expect(globalThis.setTimeout.mock.calls.map(([, ms]) => ms)).toContain(35000)
    expect(botGithub.rest.rateLimit.get).toHaveBeenCalledTimes(2)
    expect(github.rest.actions.reRunWorkflowFailedJobs).not.toHaveBeenCalled()
  })

  test('waits for the bot quota before dispatch and checks it again before retrying', async () => {
    const original = run(2, 'failure')
    github.paginate
      .mockResolvedValueOnce([{number: 2, labels: ['request-theme']}])
      .mockResolvedValueOnce([original])
      .mockResolvedValueOnce([original])
      .mockResolvedValueOnce([run(2, 'success', 2)])
    const getBudget = botGithub.rest.rateLimit.get
    getBudget.mockResolvedValueOnce(budget(499, 110)).mockResolvedValueOnce(budget(5000))
      .mockResolvedValueOnce(budget(0, 121)).mockResolvedValueOnce(budget(5000))

    await expect(massRecheckIssues.recheckThemeRequests({github, botGithub, context, ref})).resolves.toBe(1)

    expect(getBudget).toHaveBeenCalledTimes(4)
    expect(getBudget.mock.invocationCallOrder[1])
      .toBeLessThan(github.rest.actions.createWorkflowDispatch.mock.invocationCallOrder[0])
    expect(getBudget.mock.invocationCallOrder[3])
      .toBeLessThan(github.rest.actions.reRunWorkflowFailedJobs.mock.invocationCallOrder[0])
    expect(github.rest.actions.reRunWorkflowFailedJobs.mock.calls).toEqual([[{
      owner: 'Themerr', repo: 'ThemerrDB', ...apiVersionHeaders, run_id: 2
    }]])
    expect(globalThis.setTimeout.mock.calls.map(([, ms]) => ms)).toEqual([11000, 1000, 10000, 1000, 15000, 33000])
  })

  test('reports completed runs that still fail or are cancelled', async () => {
    github.paginate.mockResolvedValueOnce([{number: 2, labels: []}, {number: 3, labels: []}])
      .mockResolvedValueOnce([run(2, 'failure'), run(3, 'cancelled')])
      .mockResolvedValueOnce([run(2, 'failure', 2)])

    await expect(massRecheckIssues.recheckThemeRequests({github, botGithub, context, ref})).rejects.toThrow(
      'Re-checks failed for 2 of 2 requests: https://example.com/runs/3 (cancelled), https://example.com/runs/2 (failure)'
    )
  })

  test('times out when a dispatched run fails to finish', async () => {
    github.paginate.mockResolvedValueOnce([{number: 2, labels: []}]).mockImplementation(async () => {
      now += 20 * 60 * 1000
      return []
    })

    await expect(massRecheckIssues.recheckThemeRequests({github, botGithub, context, ref})).rejects.toThrow(
      'Timed out waiting for auto-update runs 2'
    )
  })

  test('does nothing when every request is already in approval', async () => {
    github.paginate.mockResolvedValueOnce([{number: 3, labels: [{name: 'approve-theme'}]}])

    await expect(massRecheckIssues.recheckThemeRequests({github, botGithub, context, ref})).resolves.toBe(0)

    expect(botGithub.rest.rateLimit.get).not.toHaveBeenCalled()
    expect(github.rest.actions.createWorkflowDispatch).not.toHaveBeenCalled()
  })

  test.each([
    [{}, true],
    [{state: 'closed'}, false],
    [{pull_request: {}}, false],
    [{labels: ['request-theme', 'approve-queue']}, false],
    [{labels: [{name: 'bug'}]}, false]
  ])('checks current eligibility when a dispatched run starts %#', async (overrides, eligible) => {
    const issue = {state: 'open', labels: [{name: 'request-theme'}], ...overrides}
    github.rest.issues.get.mockResolvedValueOnce({data: issue})
    const dispatchContext = {...context, issue: {}}
    jest.replaceProperty(process, 'env', {...process.env, EVENT_ISSUE_NUMBER: '8'})

    await expect(massRecheckIssues.loadThemeRequest({github, context: dispatchContext})).resolves.toBe(eligible ? issue : null)
    expect(github.rest.issues.get).toHaveBeenCalledWith({
      owner: 'Themerr', repo: 'ThemerrDB', ...apiVersionHeaders, issue_number: 8
    })
  })
})

describe('simple github-script entrypoints', () => {
  let originalEnv

  beforeEach(() => {
    originalEnv = {...process.env}
    jest.spyOn(console, 'log').mockImplementation(() => {})
  })

  afterEach(() => {
    process.env = originalEnv
    jest.restoreAllMocks()
  })

  test('updates the issue title', async () => {
    process.env.ISSUE_TITLE = 'Updated title'
    const github = {
      rest: {
        issues: {
          update: jest.fn()
        }
      }
    }

    await updateIssueTitle.run({github, context})

    expect(github.rest.issues.update).toHaveBeenCalledWith({
      owner: 'Themerr',
      repo: 'ThemerrDB',
      ...apiVersionHeaders,
      issue_number: 7,
      title: 'Updated title'
    })
  })

  test('queues an eligible submission', async () => {
    const github = {
      paginate: jest.fn(async () => []),
      rest: {
        issues: {
          listForRepo: jest.fn(),
          addLabels: jest.fn()
        }
      }
    }

    await queueEligibleSubmission.run({github, context})

    expect(github.rest.issues.addLabels).toHaveBeenCalledWith(expect.objectContaining({
      labels: ['approve-queue', 'approve-theme']
    }))
  })

  test('labels the next queued issue', async () => {
    const github = {
      paginate: jest.fn(async () => [{number: 12}]),
      rest: {
        issues: {
          listForRepo: jest.fn(),
          addLabels: jest.fn()
        }
      }
    }

    await labelNextIssue.run({github, context})

    expect(github.rest.issues.addLabels).toHaveBeenCalledWith(expect.objectContaining({
      issue_number: 12,
      labels: ['approve-theme']
    }))
  })
})
