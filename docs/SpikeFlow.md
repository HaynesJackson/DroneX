# Spike Flow


How a spike goes from a draft on the board to merged evidence in `main`.


## Assumptions
- Familiarity with the basics of Git (clone branch commit push)
- Familiarity with the [GitHub flow](https://docs.github.com/en/get-started/using-github/github-flow)

### 1. Claim the spike

Spikes start as drafts in the [Project Backlog board](https://github.com/orgs/CS361-2026-Fall-Term/projects/10/views/1). 

1. Open the draft and assign yourself.
2. Move the item to `In Progress`

### 2. Convert the draft to an issue


1. Open the draft's menu and choose **Convert to issue**.
2. Select the **DroneX** repository.

<!-- INSTRUCTION IMAGE HERE -->

The draft body will get carried over to the issue. The issue gets a number (for example `#12`). Use it in the PR step below.


### 3. Create a branch from the issue


1. Open the issue (click its number on the board).
2. In the right sidebar under `Development`, click `Create a branch`. If you already have a local branch you've been putting your evidence in, push it to the remote and link the branch to the issue.
3. Check the branch out locally:

```bash
git fetch origin
git checkout <branch-name>
```


### 4. Run the spike

Do the experiment from the issue and stay within the time box. The goal is to answer the technical question, DO NOT WRITE POLISHED CODE!!

### 5. Add the evidence

Create a folder for your spike under `spikes/`:

```
spikes/<spike-name>/
├── README.md        <- required
└── <code, screenshots, videos, evidence the spike has been completed>
```

Your `README.md` should include any notes or discoveries you have made. A failed spike still gets a `README.md`, A negative result with evidence is still a valid outcome.


### 6. Open a pull request

1. Commit and push your branch.
2. Open a PR targeting `main`.
3. In the PR description, include `Closes #<issue-number>`. This [closes the issue automatically](https://docs.github.com/en/issues/tracking-your-work-with-issues/using-issues/linking-a-pull-request-to-an-issue) when the PR merges.
4. Request a review from a teammate.


### 7. Merge and wrap up

1. After approval, merge the PR into `main`.
2. Confirm the issue closed and the board item moved to `Done`. If it didn't move on its own, move it manually.
3. Edit the issue and add relevant results (what we learned, decisions) from the spike.
4. Add the spike's row details (evidence link, decision) to the Capability Investigation Table in the [PA2 document](https://docs.google.com/document/d/14M7LL5hdfJ59iJDl4a5QU_jWGTrATA3207-iBES6WsE/edit?tab=t.0).

