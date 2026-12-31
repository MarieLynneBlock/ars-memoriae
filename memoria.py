#!/usr/bin/env python3
"""Ars Memoriae: it decides what an agent carries into its next session.

A note of Homunculus has two parts. The facts at the top are written by the loop. The account
below them is written by the agent, and nobody checked it. Memoria keeps both apart: a fact
holds as long as the file it names is untouched, and what the agent said stays a claim, is
forgotten after three later runs, and becomes more than a claim only when a person confirms it.

There is no clock, no random value, no network and no model here. The same memory and the same
workspace give the same note, byte for byte.
"""

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path

import yaml

RESULT_FORMAT = "memoria-result-1"
MEMORY_FORMAT = "memoria-memory-1"
NOTE_FORMAT = "homunculus-note-1"
VERDICT_FORMAT = "verdict-2"

FACTS = ("run", "continues", "agent", "task", "reason", "review", "changed")
TEXT_FACTS = ("run", "agent", "task", "reason")
MAYBE_FACTS = ("continues", "review")
OUTCOMES = ("failed", "not_failed", "void")
MARK = re.compile(r"sha256:[0-9a-f]{64}")

FORGET_AFTER = 3
CONFIRMED = "Confirmed by a person:"
UNCONFIRMED = "Not confirmed by anybody:"


class Refused(Exception):
    """A problem that leaves the memory and the note as they were."""


# --- reading what others wrote ------------------------------------------------------------------


class Loader(yaml.SafeLoader):
    """A loader that refuses a setting that is there twice. YAML keeps the last one without a word."""

    def construct_mapping(self, node, deep=False):
        seen = set()
        for key, _ in node.value:
            name = self.construct_object(key, deep=deep)
            if name in seen:
                raise yaml.YAMLError(f"the setting {name!r} is there twice")
            seen.add(name)
        return super().construct_mapping(node, deep)


def read_text(path, what):
    try:
        return Path(path).read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as problem:
        raise Refused(f"the {what} {path} cannot be read: {problem}")


def read_note(path):
    """Return the facts of a note and its account, one stripped line per claim."""
    lines = [line.rstrip("\r") for line in read_text(path, "note").split("\n")]
    if lines[0] != "---":
        raise Refused("a note starts with a line ---, then its facts")
    try:
        end = lines.index("---", 1)
    except ValueError:
        raise Refused("the facts of a note end with a line ---")
    try:
        facts = yaml.load("\n".join(lines[1:end]), Loader=Loader)
    except (yaml.YAMLError, TypeError) as problem:
        raise Refused(f"the facts of the note are no YAML mapping: {problem}")
    check_facts(facts)
    return facts, [line for line in (line.strip() for line in lines[end + 1:]) if line]


def check_facts(facts):
    """Refuse everything that is not the form of Homunculus. A field we do not know is a field we
    cannot judge."""
    if not isinstance(facts, dict):
        raise Refused("the facts of a note are a mapping")
    if set(facts) != {"format", *FACTS}:
        raise Refused(f"a note has these facts and no others: format, {', '.join(FACTS)}")
    if facts["format"] != NOTE_FORMAT:
        raise Refused(f"a note says format: {NOTE_FORMAT}")
    for name in TEXT_FACTS:
        if not isinstance(facts[name], str) or not facts[name]:
            raise Refused(f"the fact {name} is text and not empty")
    for name in MAYBE_FACTS:
        if facts[name] is not None and not isinstance(facts[name], str):
            raise Refused(f"the fact {name} is text or nothing")
    if not isinstance(facts["changed"], dict):
        raise Refused("the fact changed maps a path to sha256:<hex> or to nothing")
    for path, mark in facts["changed"].items():
        if not isinstance(path, str) or not path:
            raise Refused("a path in changed is text and not empty")
        if mark is not None and not (isinstance(mark, str) and MARK.fullmatch(mark)):
            raise Refused(f"the path {path} is marked neither sha256:<hex> nor nothing")


def read_verdict(path, run):
    """Return the outcome of a verdict about this run. A verdict can only make a claim less."""
    try:
        verdict = json.loads(read_text(path, "verdict"))
    except json.JSONDecodeError as problem:
        raise Refused(f"the verdict {path} is no JSON: {problem}")
    if not isinstance(verdict, dict) or verdict.get("format") != VERDICT_FORMAT:
        raise Refused(f"a verdict says format: {VERDICT_FORMAT}")
    if verdict.get("work") != run:
        raise Refused(f"the verdict is about {verdict.get('work')!r}, the note about {run!r}")
    if verdict.get("outcome") not in OUTCOMES:
        raise Refused(f"the outcome of a verdict is one of: {', '.join(OUTCOMES)}")
    return verdict["outcome"]


# --- the memory ---------------------------------------------------------------------------------


def read_memory(path):
    """Return the memory, or nothing when there is none yet."""
    if not path.exists():
        return None
    try:
        memory = json.loads(read_text(path, "memory"))
    except json.JSONDecodeError as problem:
        raise Refused(f"the memory {path} is no JSON: {problem}")
    if not isinstance(memory, dict) or memory.get("format") != MEMORY_FORMAT:
        raise Refused(f"the memory {path} says no format: {MEMORY_FORMAT}")
    if not (isinstance(memory.get("runs"), list) and isinstance(memory.get("confirmed"), list)):
        raise Refused(f"the memory {path} holds no runs")
    return memory


def need_memory(path):
    memory = read_memory(path)
    if memory is None or not memory["runs"]:
        raise Refused(f"there is nothing in the memory {path} yet")
    return memory


def write_beside(path, data, make=False):
    """Write beside the real file and then replace it, so that a problem leaves it as it was."""
    if make:
        path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".new")
        with os.fdopen(handle, "wb") as file:
            file.write(data)
        os.replace(temporary, path)
    except OSError as problem:
        if temporary is not None:
            Path(temporary).unlink(missing_ok=True)
        raise Refused(f"{path} cannot be written: {problem}")


def save_memory(path, memory):
    write_beside(path, (json.dumps(memory, indent=2) + "\n").encode("utf-8"), make=True)


# --- what is remembered -------------------------------------------------------------------------


def claims_of(memory):
    """Every claim the memory holds, in the order it was first said. The same words again are the
    same claim: it keeps its id and does not grow younger. A failed run says nothing."""
    claims, seen = [], set()
    for age, run in enumerate(memory["runs"]):
        if run["outcome"] == "failed":
            continue
        for number, text in enumerate(run["account"], 1):
            if text not in seen:
                seen.add(text)
                claims.append({"id": f"{run['run']}-{number}", "run": run["run"], "text": text, "born": age})
    return claims


def remembered(claim, memory):
    """A claim that nobody confirmed is forgotten once three later runs were added."""
    if claim["id"] in memory["confirmed"]:
        return True
    return len(memory["runs"]) - 1 - claim["born"] < FORGET_AFTER


def left_claims(memory, claims):
    """What the account of a run said and the next note will not carry, with the reason."""
    known = {claim["text"] for claim in claims}
    left = [{"what": claim["text"], "why": "forgotten"} for claim in claims if not remembered(claim, memory)]
    said = set()
    for run in memory["runs"]:
        if run["outcome"] != "failed":
            continue
        for text in run["account"]:
            if text not in known and text not in said:
                said.add(text)
                left.append({"what": text, "why": "failed"})
    return left


def in_workspace(workspace, path):
    """True when the path stays inside the workspace, with no link and no .. leading out of it."""
    if not path or not path.isprintable() or os.path.isabs(path):
        return False
    if any(part in (".", "..") for part in Path(path).parts):
        return False
    return os.path.realpath(workspace / path) == str(workspace / path)


def as_left(full, mark):
    """True when the file is as the last run that named it left it."""
    try:
        if mark is None:
            return not full.exists()
        return full.is_file() and "sha256:" + hashlib.sha256(full.read_bytes()).hexdigest() == mark
    except OSError:
        return False


def changed_of(memory, workspace):
    """The facts about files that still hold, and the ones that do not. The last run that named a
    file counts; a file that no later run named stays."""
    wanted = {}
    for run in memory["runs"]:
        wanted.update(run["facts"]["changed"])
    kept, left = {}, []
    for path, mark in wanted.items():
        if in_workspace(workspace, path) and as_left(workspace / path, mark):
            kept[path] = mark
        else:
            left.append({"what": path, "why": "changed"})
    return kept, left


# --- the new note -------------------------------------------------------------------------------


def plain(text):
    """Write a character that a terminal or a reader could take for something else as its escape
    code, so that nothing an agent wrote can start a line or a form of its own."""
    written = []
    for letter in text:
        if letter.isprintable() or letter == " ":
            written.append(letter)
        elif ord(letter) < 0x100:
            written.append(f"\\x{ord(letter):02x}")
        elif ord(letter) < 0x10000:
            written.append(f"\\u{ord(letter):04x}")
        else:
            written.append(f"\\U{ord(letter):08x}")
    return "".join(written)


def note_text(facts, confirmed, unconfirmed):
    """The note for the next run, in the form of Homunculus."""
    # YAML quotes or indents every value, so none can end the facts early, and it reads each one
    # back as it was. A claim has no such form around it, so that one is written plain.
    written = {"format": NOTE_FORMAT, **{name: facts[name] for name in FACTS}}
    head = yaml.safe_dump(written, sort_keys=False, default_flow_style=False, allow_unicode=False,
                          width=10 ** 6)
    parts = [(CONFIRMED, confirmed), (UNCONFIRMED, unconfirmed)]
    blocks = [title + "\n" + "".join(f"- {plain(text)}\n" for text in texts) for title, texts in parts if texts]
    return f"---\n{head}---\n" + "\n".join(blocks)


# --- the commands -------------------------------------------------------------------------------


def blank(result):
    return {"format": RESULT_FORMAT, "result": result, "work": None, "claims": [], "note": None,
            "left_out": [], "problem": None}


def shown(claim, memory):
    return {"id": claim["id"], "text": claim["text"], "confirmed": claim["id"] in memory["confirmed"]}


def add(arguments, memory_path):
    """Store one note: its facts as facts, every line of its account as a claim."""
    facts, account = read_note(arguments.note)
    outcome = read_verdict(arguments.verdict, facts["run"]) if arguments.verdict else None
    memory = read_memory(memory_path) or {"format": MEMORY_FORMAT, "agent": facts["agent"], "runs": [],
                                          "confirmed": []}
    if facts["agent"] != memory["agent"]:
        raise Refused(f"this memory is of the agent {memory['agent']!r}, the note of {facts['agent']!r}")
    if any(run["run"] == facts["run"] for run in memory["runs"]):
        raise Refused(f"the run {facts['run']!r} is in the memory already")
    memory["runs"].append({"run": facts["run"], "facts": {name: facts[name] for name in FACTS},
                           "outcome": outcome, "account": account})
    claims = {claim["text"]: claim for claim in claims_of(memory)}

    result = blank("added")
    result["work"] = facts["run"]
    for text in dict.fromkeys(account):
        if outcome == "failed":
            if text not in claims:
                result["left_out"].append({"what": text, "why": "failed"})
        else:
            result["claims"].append(shown(claims[text], memory))
    save_memory(memory_path, memory)
    return result


def confirm(arguments, memory_path):
    """Mark one claim as checked by a person. Only this makes a claim more than a claim."""
    memory = need_memory(memory_path)
    found = next((claim for claim in claims_of(memory) if claim["id"] == arguments.claim), None)
    if found is None:
        raise Refused(f"there is no claim {arguments.claim!r} that a person could confirm")
    if found["id"] not in memory["confirmed"]:
        memory["confirmed"].append(found["id"])
        save_memory(memory_path, memory)
    result = blank("confirmed")
    result["work"] = found["run"]
    result["claims"] = [shown(found, memory)]
    return result


def recall(arguments, memory_path):
    """Write the note for the next run: the facts that still hold, and the claims as claims."""
    workspace = Path(arguments.workspace).resolve()
    out = Path(arguments.out).resolve()
    for path, what in ((memory_path.resolve(), "memory"), (out, "new note")):
        if path == workspace or workspace in path.parents:
            raise Refused(f"the {what} may not be inside the workspace, where the agent can reach it")
    if not workspace.is_dir():
        raise Refused(f"there is no workspace at {workspace}")
    memory = need_memory(memory_path)

    claims = claims_of(memory)
    kept = [claim for claim in claims if remembered(claim, memory)]
    changed, left = changed_of(memory, workspace)
    facts = {**memory["runs"][-1]["facts"], "changed": changed}
    confirmed = [claim["text"] for claim in kept if claim["id"] in memory["confirmed"]]
    unconfirmed = [claim["text"] for claim in kept if claim["id"] not in memory["confirmed"]]
    write_beside(out, note_text(facts, confirmed, unconfirmed).encode("utf-8"))

    result = blank("recalled")
    result["work"] = facts["run"]
    result["claims"] = [shown(claim, memory) for claim in kept]
    result["note"] = str(out)
    result["left_out"] = left_claims(memory, claims) + left
    return result


# --- the command line ---------------------------------------------------------------------------


def report(result, as_json):
    """Print the result: all of it as JSON, or a few plain lines for a person."""
    if as_json:
        print(json.dumps(result, indent=2))
        return
    if result["problem"]:
        print(result["problem"], file=sys.stderr)
        return
    print(f"{result['result']} {result['work']}")
    for claim in result["claims"]:
        print(f"  {claim['id']} {'confirmed' if claim['confirmed'] else 'a claim'}: {plain(claim['text'])}")
    for left in result["left_out"]:
        print(f"  left out ({left['why']}): {plain(left['what'])}")
    if result["note"]:
        print(f"  note: {result['note']}")


def memory_of(given):
    if given:
        return Path(given)
    home = os.environ.get("MEMORIA_HOME")
    return Path(home) / "memory.json" if home else Path.home() / ".bibliotheca" / "memoria" / "memory.json"


def main(argv=None):
    parser = argparse.ArgumentParser(description="What an agent carries into its next session.")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--memory", help="the memory file, outside the workspace")
    common.add_argument("--json", action="store_true", help="print the whole result as JSON")
    commands = parser.add_subparsers(dest="command", required=True)

    stores = commands.add_parser("add", parents=[common], help="store one note")
    stores.add_argument("note", help="a note in the form of Homunculus")
    stores.add_argument("--verdict", help="a verdict about the same run")

    recalls = commands.add_parser("recall", parents=[common], help="write the note for the next run")
    recalls.add_argument("--workspace", required=True, help="the folder the agent works in")
    recalls.add_argument("--out", required=True, help="the note to write, outside the workspace")

    confirms = commands.add_parser("confirm", parents=[common], help="mark one claim as checked by a person")
    confirms.add_argument("claim", metavar="id", help="the id of the claim, as <run>-<number>")

    arguments = parser.parse_args(argv)
    try:
        result = {"add": add, "recall": recall, "confirm": confirm}[arguments.command](
            arguments, memory_of(arguments.memory))
    except Refused as problem:
        result = blank("problem") | {"problem": str(problem)}
        report(result, arguments.json)
        return 2
    report(result, arguments.json)
    return 0


if __name__ == "__main__":
    sys.exit(main())
