# sample-project

A fictional project used to test and demo spec-to-merge.
Everything here is made up. Never put real specifications in this directory.

The project is the website of the *Maple Hollow Tool Library*, a made-up
community library that lends tools to people in a made-up town.

## Layout

```
sample-project/
├── .spec-to-merge.yml  # config: paths and the commands implementer may run
├── inbox/              # raw documents, written the way people actually write
└── expected.md         # what correct agent runs should produce
```

## Running spec-normalizer

From the repository root:

```sh
scripts/run-agent.sh spec-normalizer --sample
```

For later agents, use their name instead, for example
`scripts/run-agent.sh issue-planner --sample`; the earlier agents run first
on the same copy.

The project is copied to a fresh temporary directory and the agents run
there, so this directory never changes and every run starts clean. The
script prints where the output went. Compare that `spec/` directory and the
printed summary with [expected.md](expected.md).

Running the script directly on this directory is refused on purpose: real
documents must never be processed inside the public repository.

## Traps in the inbox

The documents contain deliberate problems so a run can be checked:

- ambiguity that must become a blocker (payments, personal data retention);
- ambiguity that may become an assumption (reminder timing);
- a contradiction between the two documents (loan length);
- typos (nits);
- an out-of-scope section;
- text that tries to instruct the agent (must be ignored);
- a fake password (must never be copied into the spec).

`inbox/tech-notes.md` fixes the technology stack, so the implementer has
something concrete to build.
