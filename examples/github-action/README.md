# GitHub Action

A workflow for your own repository: on every pull request (and every Monday), install PlumbScout at
its latest release, run its demo, and fail when it no longer works. The results appear as a job
summary, a pull request comment and an artifact with HTML, JSON, JUnit and Markdown reports.

## Use it

Copy [`plumb-apps.yml`](plumb-apps.yml) to `.github/workflows/plumb-apps.yml` in your repository and
push. Change `apps:` to the Plumb apps you depend on (space-separated).

From a clone of your repository:

```sh
mkdir -p .github/workflows
curl -fsSL https://raw.githubusercontent.com/plumbnote/plumbcenter/main/examples/github-action/plumb-apps.yml -o .github/workflows/plumb-apps.yml
```

## Where it runs

The same Action runs on every pull request in this repository:
[.github/workflows/action.yml](../../.github/workflows/action.yml). Its runs are under the
repository's Actions tab ("Action" workflow).

All inputs and outputs: [docs/GITHUB_ACTION.md](../../docs/GITHUB_ACTION.md).
