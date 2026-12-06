# wl-manifest

The `wl.yaml` contract for Westerberg Lab packages: the manifest schema and the
host-selector grammar (`dws`, `rig/sglx`, and the rest), plus a check that runs
against one repository's own `wl.yaml` and nothing else.

This package holds no lab data. It knows nothing about which packages exist,
what depends on what, or which machines are real — that is `wl-orchestrator`'s
registry, a separate repository. `wl_manifest` never imports it; the
dependency runs the other way, the same one-way rule `wl-preproc` holds
against `wl-sync`. A repository depends on `wl-manifest` for the schema
without ever pulling in the registry that changes underneath it.

## Install

```
pip install wl-manifest      # not yet: see below
```

**This package has no remote and is not published.** `pip install wl-manifest`
fails today with "No matching distribution found", and the name is unclaimed on
PyPI — so until it is published there, that command could install a package
somebody else uploaded under the name. Install from a local checkout instead:

```
pip install -e /path/to/wl-manifest
```

## Check a manifest

```
$ wl-check .
note    C007  `status` has no `describes`, so nothing says which commit it was true at
$ echo $?
0
```

Notes never fail the check; only `error`-level findings do. Exit codes are `0`
no errors, `1` at least one error, `2` no manifest found.

Run it from a repository's own root, or point it at a directory or a file
directly: `wl-check ../wl-preproc`, `wl-check some/other/wl.yaml`. Findings
print one per line — a level, a code (`C001`–`C016`), a message — and the
command never raises: a malformed manifest is a finding, not a traceback.
Exit 0 means no `error`-level finding; a lone `note` still exits 0.

### Learnings and tools

Two optional lists record what a package paid to learn and what it built that
another package could copy. Both are checked for shape only; whether a topic is
a lab topic is the registry's question, not this package's.

```yaml
learnings:
  - at: docs/lessons.md          # a file in this repository
    topics: [pcb, kicad]         # a non-empty list of strings
    what: One line on what it holds and why it is worth opening.
tools:
  - name: mutation-gate          # unique within this manifest
    at: tools/mutation_gate.py   # a file or a directory
    topics: [testing]
    what: What it does.
    forked_from:                 # optional
      package: wl-xcon
      at: tools/mutation_gate.py
      commit: <40-character sha>  # or `unknown`, with a `why`
```

`forked_from.commit` is the last commit of the original this fork has been
reconciled with: copied at, carried a fix up to, or declined everything up to.

| Code | Fault |
|---|---|
| C013 | a learning or tool `at` that is missing, absolute (`/`, `~`), a placeholder (`<`) or a URL (`://`), absent from the repository, or outside it; or a learning whose `at` is a directory. The path shape is checked without a checkout; the rest needs one |
| C014 | `learnings` or `tools` that is not a list of mappings, or an item that is not a mapping; no `what`, `topics` empty or not a list of strings, or a tool with no `name` |
| C015 | `forked_from` without `package` or `at` as non-empty strings; `commit` neither a full 40-character lowercase sha nor `unknown`; or `unknown` without a `why` |
| C016 | two tools in one manifest with the same `name` |

## Check the host list

The lab's machines are listed in `hosts.yaml` in wl-stack, which owns host
identity; this package owns the file's schema.

```
$ wl-check-hosts path/to/hosts.yaml
path/to/hosts.yaml: no findings
```

The file is a YAML list, one entry per machine, planned and retired included.
Fields: `name`, `selector`, `owner` (`wl` or `wh`), `os`, `status` (`planned`,
`active`, `retired`) are required; `hardware`, `user` (a role or opaque ID,
never a person's name), `stacks`, `develops` (`all` or a list of slugs),
`deploys`, `notes` and `exceptions` are optional. `deploys` absent means
everything the class's `runs_on` implies; `[]` means nothing; a list names
packages. Each `exceptions` entry needs `rule`, `what`, `why` and `until`.

| Code | Fault |
|---|---|
| H001 | unreadable, not YAML, not a list, or an entry fails the schema (a file-level fault stops checking; a bad entry does not). A bad entry whose name repeats an earlier one yields H006 as well |
| H002 | name is not `<wl\|wh>-<class>[-<role>]<n>` (`<n>` counts from 0 and has no leading zeros), or its class is unknown |
| H003 | name prefix differs from `owner` |
| H004 | `selector` does not parse |
| H005 | the name's class or role differs from the selector's |
| H006 | duplicate `name` |
| H007 | unknown key in an entry or in one of its `exceptions` |

Exit codes match `wl-check`: `0`, `1` on any error, `2` no file found.

## What's here

`wl_manifest.models` — `PackageManifest`, `ThirdPartyDep`, `Status`, and the
schema's `Literal` aliases. `wl_manifest.hosts` — `HostSelector`, the `class`
or `class/role` grammar host identity is written in. `wl_manifest.check` — the
rules themselves, and `CheckFinding`. `wl_manifest.hostlist` — `HostEntry`, `load_hosts` and
`check_hosts` for the host list. None of it reads a registry, because there
isn't one here to read.

## License

Apache-2.0 — see `LICENSE`. Copyright 2026 Jacob A. Westerberg.

This repository was public without a licence, which means all rights reserved and
no permission to use it. Apache-2.0 applied 2026-09-05, matching the rest of the
`wl-*` family.
