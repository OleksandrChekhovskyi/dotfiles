# Code readability and comments

Code and config should communicate their behavior through names, types, structure, and tests.
Comments are for important information they cannot express clearly. This holds for shell, Python,
Lua, and Vim script alike, and for the comments that document settings in config files.

## Make the code explain itself

- Use the shortest name that is unambiguous in its scope. Include purpose, units, or state when
  relevant, but don't repeat context supplied by the containing function or module. Prefer
  `timeout_ms` and `bytes_read` to `timeout` and `r`; avoid `bytes_read_from_child_pipe` when
  `bytes_read` is clear. Conventional names such as `i`, `fd`, and `path` are fine while their
  meaning stays obvious throughout the scope.
- Keep functions at one level of abstraction and control flow straightforward. Extract a named
  operation when that makes a commented block unnecessary; don't create trivial wrappers merely
  to avoid a comment.
- Represent meaningful states with enums, named types, or named values instead of bare integers,
  strings, or clusters of interacting flags.
- Put validation close to the data or operation it protects, and refuse invalid input early.
- Remove obsolete options, branches, and workarounds. Don't explain why dead structure remains.

## Write comments for durable information

A useful comment records something a maintainer needs but cannot readily infer:

- why an obvious or simpler approach is wrong;
- portability and platform constraints, such as a BSD, macOS, Wayland, or X11 difference;
- contracts a caller must honor: inputs, errors, side effects, and ordering requirements;
- why a setting departs from its default, when that isn't evident from its name and value;
- the intent behind an inherently subtle algorithm.

State the constraint directly and as briefly as possible, in the present tense:

```sh
# FreeBSD sh and OpenBSD ksh read ENV for every interactive shell.
ENV=$HOME/.shrc
```

```python
# A failed or interrupted write must not leave a cached level behind.
state.seek(0)
state.truncate()
```

## Do not use comments to

- narrate the next statement or restate names and control flow;
- describe previous implementations, fixes, or review discussions;
- list every current caller, machine, or implementation step;
- duplicate `docs/setup.md` or the README;
- speculate about future features;
- compensate for unclear naming or unnecessarily complicated structure.

History belongs in version control. Setup and usage belong in `docs/`. Tests should express
regressions through a specific test name, fixture, and assertions; add a comment only when the
scenario remains unclear.

When changing code or config, check that nearby comments still add information and remain true.
Shorten, move, or delete them when they don't.
