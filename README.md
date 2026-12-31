# ![Ars Memoriae. Forgets on purpose.](.github/assets/banner.svg)

*Ars Memoriae*, "the art of memory". Forgets on *purpose*.

It decides in plain code what an agent carries into its next session: facts stay as long as they
hold, and what the agent only claims is never passed on as a fact.

## What it does

Homunculus, a small agent loop, leaves a note at the end of a run, and can start the next run from
one. The top of a note holds facts, written by the loop. Below them stands the account: what the
agent itself says. Nobody checked that.

Memoria sits in between. It keeps what many notes say, and writes one new note for the next run.

- A fact about a file holds while the file is as the last run that named it left it.
- Every line of an account that is not empty is one claim. A claim is passed on as a claim.
- A claim that nobody confirmed is forgotten once three later runs were added. The same words
  again are the same claim, and do not make it younger.
- The claims of a run whose verdict is `failed` are never believed. Another verdict confirms
  nothing: a judge looked at the work, not at the account.
- Only a person confirms a claim. A confirmed claim stays.
- What is left out is always in the result, with the reason.

## Run it

You need [uv](https://docs.astral.sh/uv/). It fetches PyYAML, the only dependency.

```sh
uv run memoria.py add session-7.md --verdict session-7-verdict.json
uv run memoria.py recall --workspace ~/work/book --out ~/work/next.md
uv run memoria.py confirm session-7-1
```

- `add <note>` stores one note. With `--verdict <file>` it reads a verdict about the same run.
  A note that is not in the form below is refused, and the memory stays as it was.
- `recall --workspace <folder> --out <note>` writes the note for the next run.
- `confirm <id>` marks one claim as checked by a person. The id is `<run>-<number>`, as the result
  of `add` gives it.

Every command takes `--memory <file>` and `--json`. Without `--memory` the memory is `memory.json`
in `~/.bibliotheca/memoria`, or in the folder that `MEMORIA_HOME` names. Without `--json` it prints
a few plain lines for a person.

The memory and the new note may not lie inside the workspace, so that the agent cannot change what
it is told next. Both are written beside the real file and then put in its place, so a problem
leaves the old one whole.

### Exit codes

| Code | Means |
|---|---|
| 0 | done |
| 2 | a problem; nothing was written |

There is no 1. Memoria looks for nothing, so there is no "found nothing".

### The JSON result

With `--json` every command prints one object, and it always has the same fields.

| Field | Holds |
|---|---|
| `format` | always `memoria-result-1` |
| `result` | `added`, `confirmed`, `recalled` or `problem` |
| `work` | the run the result is about, or `null` on a problem |
| `claims` | the claims of this result: `id`, `text` and `confirmed` |
| `note` | the path of the written note, else `null` |
| `left_out` | what is not carried: `what`, and `why` as `changed`, `forgotten` or `failed` |
| `problem` | the problem in one line, else `null` |

Other fields, or another meaning for one of these, need a new name after `memoria-result-1`.

### The note

`---`, then the facts as YAML, then `---`, then the account. The form is `homunculus-note-1`, with
`run`, `continues`, `agent`, `task`, `reason`, `review` and `changed`, and nothing else. `changed`
maps a path in the workspace to `sha256:<hex>` of its bytes, or to nothing when the file is not
there. A setting that stands there twice is refused, because YAML would quietly keep the last one.

The new note carries the facts of the last run added, with the file facts that still hold. Its
account has at most two parts, each only when it holds something:

```text
Confirmed by a person:
- The tests run in CI.

Not confirmed by anybody:
- All tests pass.
```

## Limits

- One memory is of one agent. A note from another agent is refused.
- Memoria reads words, not meaning. The same thing said in other words is another claim, and the
  same words again are the same claim.
- `confirm` says that a person confirmed a claim. It does not say the claim is true. A memory does
  not make an agent better.
- It counts sessions, not days. There is no clock, no random value, no network and no model: the
  same memory and the same workspace give the same note, byte for byte.
- A fact about a file says that its bytes are as the last run that named it left them. It does not
  say that the file is good.
- It does not read outside the workspace. A path that leads out of it, or through a link, is left
  out with the reason `changed`. Only files are compared, not folders.
- A verdict never confirms. Only `failed` changes anything. A verdict is read as `verdict-2`, and
  its outcome is `failed`, `not_failed` or `void`.
- In a claim, a character that a terminal or a reader could take for something else is written as
  its escape code, such as `\x1b`. That is for reading, and is not turned back. The facts come back
  exactly as they were.
- Out of scope: searching by meaning, summaries by a model, a memory for more than one agent, and
  adapters for one tool.

## The tests

```sh
uv run -m unittest discover tests
```

They use no real home folder, no key and no network.
