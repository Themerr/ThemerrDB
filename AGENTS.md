# ThemerrDB theme reviews

When reviewing `request-theme` issues, read and follow these documents first:

- [Approver Guide](docs/approverGuide.md) for queue order, bot checks, replacements, and approval steps.
- [Theme Guidelines](docs/themeGuidelines.md) for eligibility, length grades, and volume.
- [Theme Approver Guidelines](docs/themeApproverGuidelines.md) for musical fit, source quality, and exceptions.
- [Bot Commands](docs/botCommands.md) for the GitHub comment syntax.

Perform requested reviews on GitHub unless the user asks for a dry run or recommendations only. Judge the
soundtrack alone. Ignore the visuals, including scenes and credits, when deciding whether the audio is suitable.
Use the follow-up timing below in place of the Approver Guide's approximate one-week wait.

## Verify the submission

Within the requested scope, handle day-six follow-ups first, then review the oldest open requests unless the
user specifies another order. Read the issue, labels, discussion, linked duplicate requests,
and proposed diff. Confirm the latest LizardByte-Bot review reflects the latest submission. Use only the
`youtube_theme_url` row in that bot table to open the submitted video. If validation is stale or missing, defer
approval until the bot has checked the current submission.

Confirm the exact work, year, and scope. Use soundtrack credits, official releases, or other reliable sources to
identify the music you hear. Explain why it represents the requested work. A collection or franchise can use a
theme from any one member. Use the
[collection and franchise criteria](docs/themeApproverGuidelines.md#collection-and-franchise-themes) to judge
how well the track fits the group. For replacements, listen to the existing theme when available and weigh the
change in musical fit, recording quality, and regional availability.

## Listen to the entire upload

Use GPT-6.3 Astra or a newer model with
[direct audio understanding](https://help.openai.com/en/articles/20001743-analyze-uploaded-audio-with-audio-understanding).
Before reviewing a batch, confirm the current session can hear audio clips returned by the tool. If it receives
only transcripts or cannot hear the clips, stop and report the limitation before taking any GitHub action.

1. From the repository root, use [the staging script](scripts/stage_theme_audio.py) in the project's uv
   environment. Replace the placeholders with the issue number and the canonical URL from the current bot
   comment's `youtube_theme_url` row.

   ```sh
   uv run --locked --extra dev python scripts/stage_theme_audio.py <issue_number> "<youtube_url>"
   ```

   Use the file path printed by the script as the review's audio source. By default, it stages audio beneath
   `Documents/Codex/ThemerrDB/theme-review-audio` as `<issue_number>-<video_id>.<ext>`; append
   `--staging-dir "<task-owned-directory>"` to use an isolated staging directory. The script follows Themerr's
   default AAC preference with Opus fallback, validates the complete audio, and refuses to overwrite existing
   files. If staging fails, mark the listening review incomplete. Use FFmpeg to prepare temporary clips at the
   original speed and level.

2. Feed the actual audio to the model through its native audio input. For example, return MP3 clips with
   `audio(dataUrl)` in the JavaScript tool. Use short, slightly overlapping clips, track their offsets, and cover
   the full runtime through the end of the audio. Keep processing local apart from model input. Avoid third-party
   analysis services and personal browser sessions.
3. Listen for the first clearly audible music, slow fades, distortion, dropouts, abrupt edits, dialogue, and
   added effects. If a sound could belong to the song,
   replay that passage against an official recording of the same cut when available.
4. Note when the theme ends and what follows. Check for silence, unrelated music, narration, or promotional
   audio. Report the duration of any significant post-roll.
5. Remove this review's staged audio, temporary clips, and other review scratch files when finished. Preserve
   files belonging to other reviews.

Waveforms, transcripts, metadata, and silence detection can help locate problems. They cannot establish what was
heard. If audio is unavailable, omitted by the tool, or only partly reviewed, identify the gap and mark the
listening review incomplete. Never recommend approval on that basis.

## File replacements for unavailable themes

When the maintainer requests a replacement run, start from
[`unavailable_themes.json`](https://github.com/Themerr/ThemerrDB/blob/database/unavailable_themes.json).
Match each entry to the live `database` branch by item type and provider ID. Confirm that its theme URL still
matches the report and that a successful YouTube lookup still shows it as unavailable. Check for open requests
for the same item, including queued requests and any unlabeled issue left by a previous run. Recheck the
database and open requests immediately before filing.

Find and verify the replacement before creating an issue or applying `request-theme`, since issues from
trusted submitters can enter the approval queue automatically. Use a read-only YouTube lookup to validate
the candidate and get its canonical watch URL before there is a bot comment. Verify the recording against
reliable soundtrack sources and complete the full listening review above. Leave the item for another run if
the existing theme's status or the candidate's identity, availability, or audio review is uncertain.

When API submission is authorized, match the current [`theme.yml`](.github/ISSUE_TEMPLATE/theme.yml) exactly.
Use these headings and blank lines with the provider URL, the canonical YouTube URL, and a concise reason that
identifies the old upload and explains why the reviewed recording fits the item:

```markdown
### Database URL

<provider URL>

### YouTube Theme Song Video URL

<canonical YouTube watch URL>

### Additional Information

- [x] This is a replacement request. If checked, please provide a reason below.

### Replacement Reason

<replacement reason>
```

Read the issue back before applying `request-theme` so the labeling event runs the normal validation workflow.
Use GitHub's issue and label state to resume after an interrupted submission. Verify the applied label and
check the bot's canonical URL and queue status when available. If the bot closes the issue or reports an
exception, review that result before retrying.

## Act on GitHub

Before each action, refresh the issue, comments, labels, and bot table. Review any changed submission again.
Post commands as new comments starting with the command, without Markdown formatting. Check for pending or
completed actions before retrying. Verify each result on GitHub.

- **Acceptable:** Once validation and listening are complete, follow the scheduled update guidance in the
  Approver Guide and post `@LizardByte-bot approve`. Skip requests already queued or approved.
- **Needs an alternative:** Check for a suitable auto-closed request first (see below). Otherwise, post
  `/question` with a specific reason, a timestamp when relevant, and a request for a better source. If you
  found a suitable alternative, listen to it in full and suggest its exact URL in the question. For example:

  ```text
  /question There's dialogue over the music at 0:40–0:46. Could you update the request to use this clean recording instead? <youtube_url>
  ```

- **Review incomplete:** Explain the blocker in the report. Ask the submitter for a different source only
  when the problem is with their submission.

### Follow up before automatic closure

1. Verify that the bot applied `question`. Check the issue timeline for the latest application of each active
   `question` or `exception` label. The [hourly closer](src/github-scripts/close-expired-issue-labels.js)
   can close the issue when either label reaches seven days. A comment alone does not reset the timer.
2. Check for replies and edits since the suggestion. If the submitter responded, address their response or
   review their update. Avoid repeating an unanswered question.
3. After six full days (144 hours) without a response to the specific suggestion, while the issue is still
   open and before the seven-day cutoff, post `@LizardByte-bot edit <youtube_url>` with the exact URL previously
   proposed via `/question`. Never silently substitute a different URL. If there is no vetted alternative or
   the deadline precedes eligibility, flag it for the maintainer.
4. Verify that the edit changed the URL and stopped the `question` timer. The
   [relabel workflow](.github/workflows/Relabel_issue.yml) skips bot edits, so check the live labels.
   If the edit resolved the question and no other question is outstanding, remove any lingering `question`
   label and verify it cleared. Check any remaining `exception` separately. Flag a failed edit or remaining
   closure risk immediately. Wait for fresh validation and confirm the canonical URL matches the recording
   you reviewed before approving.

### Prefer a better auto-closed request

The `duplicate` label can also indicate a replacement for an existing database entry. Verify the bot's closure
comment links the competing requests, and match the item type and database ID. Review both submissions.
If the open request is unsuitable and the other is acceptable and was closed solely because of the conflict:

1. Comment `Closing in favor of #XYZ` on the open request, substituting the better request's number.
2. Close the unsuitable request as not planned and verify it is closed.
3. Reopen the better request. Post `@LizardByte-bot check` if validation needs refreshing. Verify it remains
   open and passes current checks, then approve it using the normal command.

If interrupted, check both issues and resume at the first unfinished step. Report any failed handoff promptly.

## Report results

Link each issue and summarize the decision, evidence, timestamps, and actions taken. Distinguish queued
approvals from completed database updates. For pending suggestions, give the day-six edit time and earliest
automatic closure time in UTC so the next review can prioritize them.
