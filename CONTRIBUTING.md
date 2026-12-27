# Write for a quick review

Use Markdown for issues, pull requests, documentation, release notes and technical reports. The same
standard applies to people, Claude and Codex.

## Issues and pull requests

Give the change a short, descriptive title. A reviewer should understand it in 30 seconds.

- **Objective** explains who needs the change and why.
- **Requirements** list the expected behaviour and constraints.
- **Acceptance Criteria** use one Markdown checkbox (`- [ ]`) per measurable result. Check it only
  when you have evidence.

Prefer concise bullets. If a routine ticket needs prose, keep it within 10–15 short sentences.

## Formatting

- Use clear headings, dash bullets and blank lines between headings, paragraphs and sections.
- Put commands, filenames, configuration values and code references in backticks.
- Use a table when it makes a comparison easier to read.
- Cut jargon, repetition and details that belong in linked material.
- Run Prettier and markdownlint on changed Markdown files using the project's configuration.

Apply the standard when you create or revise content. Leave unrelated issues and files alone.

## Shell checks

The shared shell workflow checks tracked `.sh` and `.bash` files changed in a pull request. It uses
ShellCheck 0.12.0 and shfmt 3.15.0. Deleted files and unchanged files stay outside the check. The
workflow runs on a GitHub-hosted `ubuntu-24.04` runner with read access to repository contents.

A private repository with few hosted minutes can run the check on its own runners. Set `runs-on`
under `with` to the runner as JSON, such as `'["self-hosted","Linux","zsoftly-yow"]'`. The runner
needs python3, curl, sha256sum, tar with xz, and git.

Leave `directory` empty to check every changed shell file. To limit the check to one part of a
repository, set it to a relative directory at the pull request head, such as `zcp`. The checker
rejects missing directories, absolute paths, traversal and redundant separators.

When a scoped check is required, add `directory: path/to/component` under `with`.

Add this job to an existing `pull_request` workflow. Replace both instances of `REVIEWED_COMMIT_SHA`
with the same reviewed 40-character commit from `zsoftly/.github`. If the repository already runs
ShellCheck, integrate the shared check into the existing shell lint workflow and keep its other
checks.

```yaml
shell-lint:
  permissions:
    contents: read
  uses: zsoftly/.github/.github/workflows/shell-lint.yml@REVIEWED_COMMIT_SHA
  with:
    base-ref: ${{ github.event.pull_request.base.sha }}
    head-ref: ${{ github.event.pull_request.head.sha }}
    tools-ref: REVIEWED_COMMIT_SHA
```

To run the same selection locally, check out the head commit under review and run the shared
`scripts/shell-lint/check.py` with the caller repository path, base SHA and head SHA. Put the pinned
linters on `PATH` or pass their paths with `--shellcheck` and `--shfmt`.
