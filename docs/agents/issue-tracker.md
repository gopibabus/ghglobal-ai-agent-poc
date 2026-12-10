# GitHub issue tracker

Issues and specs live in `gopibabus/ghglobal-ai-agent-poc`. Use `gh` with
`--repo gopibabus/ghglobal-ai-agent-poc` for issue commands and use the same
repository in API paths.

## Issues

- Publish a spec or ticket with `gh issue create --title "<title>" --body-file "<path>"`.
- Fetch an issue with `gh issue view <number> --json number,title,body,labels,comments`.
- List issues with `gh issue list --json number,title,body,labels`, adding `--state` and `--label` filters as needed.
- Apply and remove labels with `gh issue edit <number> --add-label "<label>"` or `--remove-label "<label>"`.
- Record a resolution with `gh issue comment <number> --body-file "<path>"`, then close with `gh issue close <number>`.

## Sub-issues and dependencies

In these examples, `<repo>` stands for `gopibabus/ghglobal-ai-agent-poc`.
Get an issue's numeric database ID with `gh api repos/<repo>/issues/<number> --jq .id`.

- Attach an existing child to its parent with `gh api --method POST repos/<repo>/issues/<parent>/sub_issues -F sub_issue_id=<child-id>`. If sub-issues are unavailable, put `Part of #<parent>` in the child and link the child in the parent's task list.
- Add a blocker with `gh api --method POST repos/<repo>/issues/<child>/dependencies/blocked_by -F issue_id=<blocker-id>`. If dependencies are unavailable, put `Blocked by: #<number>` at the top of the child body.
- Count open blockers with `gh api --paginate repos/<repo>/issues/<number>/dependencies/blocked_by --jq '.[] | select(.state == "open") | .number'` and count the returned lines. For a `Blocked by:` line, check the state of each referenced issue.

## Pull requests as a triage surface

**PRs as a request surface: no.**

## Wayfinding

- Store the map in an issue labeled `wayfinder:map` with Notes, Decisions-so-far, and Fog sections.
- Link decision tickets as sub-issues of the map and use `wayfinder:<type>` labels for `research`, `prototype`, `grilling`, and `task`.
- Work on the first open, unassigned, unblocked child in map order. Claim it with `gh issue edit <number> --add-assignee @me`.
- Resolve the ticket by posting the answer and closing it, then add a summary and a link to Decisions-so-far on the map.
