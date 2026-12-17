# Git workflow test sandbox

This repository is currently a sandbox for practicing Git branches, pull requests, merges, and automated regression tests.

Tests use temporary local repositories and do not access network devices or remote services.

## Run all tests

Requires Python 3.7 or newer and Git 2.28 or newer on `PATH`. CI uses Python 3.12. In the repository root:

```sh
git --version
python -m unittest discover -s tests -v
```

Use `python3` if your system does not provide `python`. The suite covers merge, conflict resolution, revert, and index/worktree recovery. GitHub Actions runs the same suite on Linux and Windows for pull requests and pushes to `main`.

## Workflow

Create a feature branch, implement and test an independent change, review its diff, and merge the pull request when ready.
