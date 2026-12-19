#!/usr/bin/env python3
"""Small-crew workflow coordinator with hard role boundaries and circuit breakers."""

from __future__ import annotations

import argparse
import fnmatch
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROLE_RE = re.compile(r"^[a-z][a-z0-9-]*$")
HEX_SHA_RE = re.compile(r"^[0-9a-fA-F]{7,40}$")
URL_RE = re.compile(r"^https?://\S+$")
EXT_RE = re.compile(r"\.[A-Za-z0-9]*[A-Za-z][A-Za-z0-9]*$")
HEADER_RE = re.compile(
    r"^\[(?P<from>[a-z][a-z0-9-]*)\s*->\s*(?P<to>[a-z][a-z0-9-]*)\]\s*"
    r"(?:Status|状态)\s*[:：]\s*(?P<status>READY|FAIL|BLOCKED)\s*"
    r"[（(]\s*[Rr]ound\s+(?P<round>\d+)\s*/\s*(?P<max_rounds>\d+)\s*[)）]\s*$"
)
FIELD_RE = re.compile(r"^(?P<label>[^:：]+?)\s*[:：]\s*(?P<value>.*)$")

LABEL_MAP = {
    "conclusion": "conclusion",
    "结论": "conclusion",
    "pointers": "pointers",
    "产物/指针": "pointers",
    "产物": "pointers",
    "指针": "pointers",
    "evidence": "evidence",
    "关键证据": "evidence",
    "touched": "touched",
    "改动": "touched",
    "next": "next",
    "下一步请求": "next",
}

DEFAULT_ROLE_CARDS: dict[str, dict[str, list[str]]] = {
    "env": {
        "Own": ["Local environment setup, dependencies, and runtime configuration."],
        "Forbid": [
            "Editing implementation source files.",
            "Judging final acceptance or declaring the goal DONE.",
        ],
        "Artifact": ["Environment setup scripts/config and verification logs under logs/."],
        "Escalate": ["Missing credentials, permissions, paid services, or ambiguous requirements -> BLOCKED to human."],
    },
    "impl": {
        "Own": ["Implementation files required to satisfy goal.md."],
        "Forbid": [
            "Declaring its own work passed or closing the goal as DONE.",
            "Editing environment setup owned by env.",
        ],
        "Artifact": ["Code/config diffs, commits, and test run logs under logs/."],
        "Escalate": ["Spec ambiguity, missing secrets, irreversible actions, or env blockers -> BLOCKED to human."],
    },
    "verify": {
        "Own": ["reports/ only."],
        "Forbid": [
            "Editing any implementation or environment file.",
            "Reading the implementer's session transcript.",
        ],
        "Artifact": ["Independent verification report under reports/ judging only goal.md + artifacts."],
        "Escalate": ["Unverifiable criteria, missing access, or contradictory goals -> BLOCKED to human."],
    },
}

MAX_NON_EMPTY_LINES = 15
MAX_LINE_LEN = 200
MAX_EVIDENCE_LINES = 5


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def die(msg: str, code: int = 2) -> None:
    print(f"trio: ERROR: {msg}", file=sys.stderr)
    raise SystemExit(code)


def state_path(task_dir: Path) -> Path:
    return task_dir / "state.json"


def load_state(task_dir: Path) -> dict:
    sp = state_path(task_dir)
    if not sp.is_file():
        die(
            f"missing {sp}. Run `trio.py init {task_dir} --goal \"...\"` first "
            "or pass the correct task directory."
        )
    try:
        return json.loads(sp.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        die(f"invalid JSON in {sp} ({exc}). Fix or re-initialize the task directory.")
    raise AssertionError("unreachable")


def save_state(task_dir: Path, state: dict) -> None:
    state_path(task_dir).write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")


def parse_roles(raw: str) -> list[str]:
    roles = [r.strip() for r in raw.split(",") if r.strip()]
    if not roles:
        die("--roles cannot be empty. Pass 2-4 comma-separated roles, e.g. --roles env,impl,verify.")
    if len(roles) < 2:
        die(f"only {len(roles)} role given ({', '.join(roles)}). Provide 2-4 roles, e.g. --roles impl,verify.")
    if len(roles) >= 5:
        die(f"{len(roles)} roles given; split the task; crews stay ~3 roles (2-4 allowed).")
    seen: set[str] = set()
    for role in roles:
        if role == "human":
            die("role name 'human' is reserved. Choose another role name matching [a-z][a-z0-9-]*. ")
        if not ROLE_RE.match(role):
            die(f"invalid role name '{role}'. Use lowercase letters, digits, and hyphens starting with a letter.")
        if role in seen:
            die(f"duplicate role '{role}'. List each role name only once in --roles.")
        seen.add(role)
    return roles


def parse_own(raw_items: list[str], roles: list[str]) -> dict[str, list[str]]:
    own: dict[str, list[str]] = {r: [] for r in roles}
    for item in raw_items:
        if "=" not in item:
            die(f"invalid --own value '{item}'. Use the format ROLE=GLOB, e.g. --own impl='src/**'.")
        role, glob_pat = item.split("=", 1)
        role = role.strip()
        glob_pat = glob_pat.strip()
        if role not in own:
            die(f"--own references unknown role '{role}'. Use one of: {', '.join(roles)}.")
        if not glob_pat:
            die(f"--own pattern for '{role}' is empty. Pass a glob like --own {role}='path/**'.")
        own[role].append(glob_pat)
    return own


def render_role_card(role: str, own_globs: list[str]) -> str:
    defaults = DEFAULT_ROLE_CARDS.get(role)
    own_lines: list[str] = []
    if defaults:
        own_lines.extend(f"- {item}" for item in defaults["Own"])
    for pat in own_globs:
        own_lines.append(f"- `{pat}`")
    forbid_lines = [f"- {item}" for item in defaults["Forbid"]] if defaults else []
    artifact_lines = [f"- {item}" for item in defaults["Artifact"]] if defaults else []
    escalate_lines = [f"- {item}" for item in defaults["Escalate"]] if defaults else []

    def section(title: str, lines: list[str]) -> str:
        body = "\n".join(lines) if lines else "- (fill in)"
        return f"## {title}\n\n{body}\n"

    return (
        f"# Role: {role}\n\n"
        + section("Own", own_lines)
        + "\n"
        + section("Forbid", forbid_lines)
        + "\n"
        + section("Artifact", artifact_lines)
        + "\n"
        + section("Escalate", escalate_lines)
    )


def cmd_init(args: argparse.Namespace) -> int:
    task_dir = Path(args.task_dir)
    if state_path(task_dir).exists():
        die(
            f"{state_path(task_dir)} already exists. Choose a new task directory "
            "or run `trio.py status` to inspect the existing crew."
        )
    goal_text = args.goal.strip()
    if not goal_text:
        die("--goal cannot be empty. Pass a concise description of the target outcome.")
    if args.max_rounds < 1:
        die("--max-rounds must be at least 1. Pass e.g. --max-rounds 3.")

    roles = parse_roles(args.roles)
    if args.verifier is None:
        verifiers = ["verify"] if "verify" in roles else []
    else:
        verifiers = [v.strip() for v in args.verifier.split(",") if v.strip()]
        if not verifiers:
            die("--verifier cannot be empty. Omit it or pass a role from --roles.")
        unknown = [v for v in verifiers if v not in roles]
        if unknown:
            die(f"--verifier references unknown role(s): {', '.join(unknown)}. Use one of: {', '.join(roles)}.")

    own = parse_own(args.own or [], roles)

    for sub in ("roles", "handoffs", "logs", "reports"):
        (task_dir / sub).mkdir(parents=True, exist_ok=True)

    goal_md = (
        f"# Goal\n\n{goal_text}\n\n"
        "## Done when\n\n"
        "- [ ] (replace with checkable acceptance criteria)\n"
    )
    (task_dir / "goal.md").write_text(goal_md, encoding="utf-8")

    for role in roles:
        card = render_role_card(role, own[role])
        (task_dir / "roles" / f"{role}.md").write_text(card, encoding="utf-8")

    state = {
        "version": 1,
        "goal_file": "goal.md",
        "roles": roles,
        "verifiers": verifiers,
        "own": own,
        "max_rounds": args.max_rounds,
        "round": 1,
        "status": "OPEN",
        "blocked_reason": None,
        "history": [],
        "touches": {},
    }
    save_state(task_dir, state)
    print(f"trio: initialized {task_dir} with roles={','.join(roles)} max_rounds={args.max_rounds}")
    return 0


def split_csv(raw: str) -> list[str]:
    return [tok.strip() for tok in re.split(r"[,，]", raw) if tok.strip()]


def is_ping_pong(touchers: list[str]) -> tuple[str, str] | None:
    if len(touchers) >= 3:
        a, b, c = touchers[-3], touchers[-2], touchers[-1]
        if a == c and a != b:
            return (a, b)
    return None


def pointer_exists(token: str, task_dir: Path) -> bool:
    p = Path(token)
    if p.is_absolute():
        return p.exists()
    return p.exists() or (task_dir / p).exists()


def validate_pointer(token: str, task_dir: Path) -> None:
    if URL_RE.match(token):
        return
    if HEX_SHA_RE.match(token):
        return
    if "/" in token or EXT_RE.search(token):
        if not pointer_exists(token, task_dir):
            die(
                f"pointer '{token}' does not exist (checked cwd and {task_dir}). "
                "Write the artifact to disk first, or pass a valid path, URL, commit SHA, or bare id."
            )


def find_owner_roles(rel_path: str, own_map: dict[str, list[str]], exclude: str) -> list[str]:
    owners = []
    for role, globs in own_map.items():
        if role == exclude or not globs:
            continue
        if any(fnmatch.fnmatch(rel_path, pat) for pat in globs):
            owners.append(role)
    return owners


def normalize_touched_path(raw: str) -> str:
    cleaned = raw.strip()
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    return cleaned


def parse_handoff(text: str, state: dict, task_dir: Path) -> dict:
    raw_lines = text.splitlines()
    for idx, line in enumerate(raw_lines, start=1):
        if len(line) > MAX_LINE_LEN:
            die(
                f"line {idx} is {len(line)} chars (max {MAX_LINE_LEN}). "
                "Move raw logs to logs/ (e.g. via `trio.py run`) and pass only the file path."
            )

    non_empty = [(idx, line) for idx, line in enumerate(raw_lines, start=1) if line.strip()]
    if not non_empty:
        die(
            "handoff note is empty. Provide header line "
            f"`[<from> -> <to>] Status: READY|FAIL|BLOCKED (Round {state['round']}/{state['max_rounds']})` "
            "plus Conclusion, Pointers, Evidence, and Next."
        )
    if len(non_empty) > MAX_NON_EMPTY_LINES:
        die(
            f"handoff note has {len(non_empty)} non-empty lines (max {MAX_NON_EMPTY_LINES}). "
            "Move details and logs to logs/ or reports/ and keep only pointers and <=5 evidence bullets."
        )

    expected_header = f"[<from> -> <to>] Status: READY|FAIL|BLOCKED (Round {state['round']}/{state['max_rounds']})"
    first_idx, first_line = non_empty[0]
    m_hdr = HEADER_RE.match(first_line.strip())
    if not m_hdr:
        die(
            f"invalid header on line {first_idx}: '{first_line.strip()}'. "
            f"Expected: {expected_header}"
        )

    sender = m_hdr.group("from")
    receiver = m_hdr.group("to")
    status = m_hdr.group("status")
    hdr_round = int(m_hdr.group("round"))
    hdr_max = int(m_hdr.group("max_rounds"))

    valid_actors = set(state["roles"]) | {"human"}
    if sender not in valid_actors:
        die(
            f"unknown sender '{sender}'. "
            f"Use one of: {', '.join(state['roles'])}, human."
        )
    if receiver not in valid_actors:
        die(
            f"unknown recipient '{receiver}'. "
            f"Use one of: {', '.join(state['roles'])}, human."
        )
    if sender == receiver:
        die(f"sender and recipient cannot both be '{sender}'. Address the handoff to another role or human.")

    if hdr_round != state["round"] or hdr_max != state["max_rounds"]:
        correct = f"[{sender} -> {receiver}] Status: {status} (Round {state['round']}/{state['max_rounds']})"
        die(
            f"round mismatch: got Round {hdr_round}/{hdr_max}, expected Round {state['round']}/{state['max_rounds']}. "
            f"Update line 1 to: {correct}"
        )

    fields: dict[str, str] = {}
    evidence: list[str] = []
    in_evidence = False

    for line_no, line in non_empty[1:]:
        stripped = line.strip()
        if in_evidence and stripped.startswith("- "):
            evidence.append(stripped[2:].strip())
            if len(evidence) > MAX_EVIDENCE_LINES:
                die(
                    f"too many Evidence lines (max {MAX_EVIDENCE_LINES}). "
                    "Put full output under logs/ or reports/ and keep at most 5 summary bullets."
                )
            continue

        m_field = FIELD_RE.match(stripped)
        if not m_field:
            if in_evidence:
                die(
                    f"invalid Evidence bullet on line {line_no}: '{stripped}'. "
                    "Start each evidence line with '- ' or begin the next field label."
                )
            die(
                f"unrecognized line {line_no}: '{stripped}'. "
                "Use labeled lines: Conclusion:, Pointers:, Evidence:, Touched: (optional), Next:."
            )

        label_key = LABEL_MAP.get(m_field.group("label").strip().lower())
        if label_key is None:
            die(
                f"unknown field '{m_field.group('label').strip()}' on line {line_no}. "
                "Allowed fields: Conclusion, Pointers, Evidence, Touched, Next."
            )
        if label_key in fields:
            die(f"duplicate field '{label_key}' on line {line_no}. Include each field only once.")

        val = m_field.group("value").strip()
        fields[label_key] = val
        if label_key == "evidence":
            in_evidence = True
            if val:
                die(
                    f"put Evidence items on following lines starting with '- ' (line {line_no})."
                )
        else:
            in_evidence = False

    for req in ("conclusion", "pointers", "next"):
        if not fields.get(req):
            die(f"missing or empty required field '{req.capitalize()}'. Add `{req.capitalize()}: ...` to the note.")

    pointers = split_csv(fields["pointers"])
    if not pointers:
        die("Pointers must contain at least one path, commit SHA, run id, or URL.")
    for tok in pointers:
        validate_pointer(tok, task_dir)

    touched = [normalize_touched_path(t) for t in split_csv(fields.get("touched", ""))]

    return {
        "from": sender,
        "to": receiver,
        "status": status,
        "round": hdr_round,
        "conclusion": fields["conclusion"],
        "pointers": pointers,
        "evidence": evidence,
        "touched": touched,
        "next": fields["next"],
    }


def is_verifier(role: str, state: dict) -> bool:
    verifiers = set(state.get("verifiers", []))
    return role == "verify" or role in verifiers


def cmd_handoff(args: argparse.Namespace) -> int:
    task_dir = Path(args.task_dir)
    state = load_state(task_dir)

    if state["status"] in ("BLOCKED", "DONE"):
        reason = f" ({state['blocked_reason']})" if state.get("blocked_reason") else ""
        die(
            f"crew is currently {state['status']}{reason}. "
            f"Run `trio.py resume {task_dir} --note \"...\"` after the human decides."
        )

    if args.note_file == "-":
        note_text = sys.stdin.read()
    else:
        note_path = Path(args.note_file)
        if not note_path.is_file():
            die(f"handoff note file '{note_path}' does not exist. Pass a valid file path or '-' for stdin.")
        note_text = note_path.read_text(encoding="utf-8")

    parsed = parse_handoff(note_text, state, task_dir)
    sender = parsed["from"]
    receiver = parsed["to"]
    h_status = parsed["status"]

    if h_status == "BLOCKED" and receiver != "human":
        die(
            f"BLOCKED handoff must be addressed to 'human' (got '{receiver}'). "
            f"Change line 1 recipient to `[{sender} -> human] Status: BLOCKED (Round {state['round']}/{state['max_rounds']})`."
        )
    if h_status == "READY" and receiver == "human" and not is_verifier(sender, state):
        die(
            f"only the verifier can close the goal ('{sender}' is not a verifier). "
            f"Address READY to the verifier role instead of 'human'."
        )

    own_map: dict[str, list[str]] = state.get("own", {})
    sender_globs = own_map.get(sender, [])
    if sender_globs:
        for rel_file in parsed["touched"]:
            if not any(fnmatch.fnmatch(rel_file, pat) for pat in sender_globs):
                owners = find_owner_roles(rel_file, own_map, exclude=sender)
                target = ", ".join(owners) if owners else "human"
                die(
                    f"'{rel_file}' is not yours ({sender} owns {', '.join(sender_globs)}): "
                    f"hand it to {target}."
                )

    next_n = sum(1 for entry in state["history"] if "n" in entry) + 1
    filename = f"{next_n:03d}-{sender}-{receiver}-{h_status}.md"
    handoffs_dir = task_dir / "handoffs"
    handoffs_dir.mkdir(parents=True, exist_ok=True)
    out_path = handoffs_dir / filename
    out_path.write_text(note_text, encoding="utf-8")

    state["history"].append(
        {
            "n": next_n,
            "from": sender,
            "to": receiver,
            "status": h_status,
            "round": parsed["round"],
            "file": out_path.as_posix(),
            "ts": utc_now(),
        }
    )

    touches: dict[str, list[str]] = state.setdefault("touches", {})
    blocked_reason: str | None = None
    for rel_file in parsed["touched"]:
        lst = touches.setdefault(rel_file, [])
        lst.append(sender)
        pp = is_ping_pong(lst)
        if pp and blocked_reason is None:
            blocked_reason = f"ping-pong on {rel_file} between {pp[0]} and {pp[1]}"

    if h_status == "FAIL":
        state["round"] += 1
        if state["round"] > state["max_rounds"] and blocked_reason is None:
            blocked_reason = f"no convergence after {state['max_rounds']} rounds"
    elif h_status == "BLOCKED":
        if blocked_reason is None:
            blocked_reason = parsed["conclusion"]
    elif h_status == "READY" and receiver == "human":
        if blocked_reason is None:
            state["status"] = "DONE"
            state["blocked_reason"] = None

    if blocked_reason is not None:
        state["status"] = "BLOCKED"
        state["blocked_reason"] = blocked_reason

    save_state(task_dir, state)

    print(
        f"trio: {out_path.as_posix()} (Round {parsed['round']}/{state['max_rounds']}) "
        f"-> deliver this path to {receiver}"
    )
    if state["status"] == "BLOCKED":
        print(
            "\nSTOP: crew is now BLOCKED — ask the human before taking any further action.\n"
            f"Reason: {state['blocked_reason']}\n"
            f"After the human decides, run: trio.py resume {task_dir} --note \"<decision>\"\n"
        )
        return 3
    return 0


def first_goal_line(task_dir: Path, state: dict) -> str:
    goal_file = task_dir / state.get("goal_file", "goal.md")
    if not goal_file.is_file():
        return "(goal.md missing)"
    for line in goal_file.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            return stripped
    return "(empty goal)"


def cmd_status(args: argparse.Namespace) -> int:
    task_dir = Path(args.task_dir)
    state = load_state(task_dir)
    goal = first_goal_line(task_dir, state)
    status_line = f"Status: {state['status']}"
    if state.get("blocked_reason"):
        status_line += f" ({state['blocked_reason']})"

    lines = [
        f"Goal: {goal}",
        status_line,
        f"Round {state['round']}/{state['max_rounds']}",
    ]
    handoffs = [h for h in state["history"] if "n" in h][-3:]
    if handoffs:
        lines.append("Last handoffs:")
        for h in handoffs:
            lines.append(
                f"  - {h['file']} [{h['from']}->{h['to']} {h['status']} R{h['round']}]"
            )
    else:
        lines.append("Last handoffs: (none)")

    print("\n".join(lines[:10]))
    return 0


def cmd_resume(args: argparse.Namespace) -> int:
    task_dir = Path(args.task_dir)
    state = load_state(task_dir)
    if state["status"] not in ("BLOCKED", "DONE"):
        die(
            f"cannot resume when status is '{state['status']}'. "
            "`trio.py resume` only applies when status is BLOCKED or DONE."
        )
    note = args.note.strip()
    if not note:
        die("--note cannot be empty. Record the human decision, e.g. --note \"approved option A\".")

    state["history"].append(
        {
            "type": "resume",
            "from": "human",
            "note": note,
            "ts": utc_now(),
        }
    )
    state["status"] = "OPEN"
    state["blocked_reason"] = None
    state["round"] = 1

    touches: dict[str, list[str]] = state.get("touches", {})
    for rel_file in list(touches.keys()):
        if is_ping_pong(touches[rel_file]):
            del touches[rel_file]

    save_state(task_dir, state)
    print(f"trio: resumed {task_dir} at Round 1/{state['max_rounds']}")
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    task_dir = Path(args.task_dir)
    if not state_path(task_dir).is_file():
        die(f"missing {state_path(task_dir)}. Run `trio.py init {task_dir} --goal \"...\"` first.")

    name = args.name.strip()
    if not name or "/" in name or ".." in name or name in (".",):
        die(f"invalid log name '{args.name}'. Use a simple filename stem without '/' or '..'.")

    cmd = list(args.cmd)
    if cmd and cmd[0] == "--":
        cmd = cmd[1:]
    if not cmd:
        die("missing command. Pass it after `--`, e.g. `trio.py run <dir> test -- pytest`.")

    logs_dir = task_dir / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    log_path = logs_dir / f"{name}.log"

    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    output = proc.stdout or ""
    log_path.write_text(output, encoding="utf-8")

    print(f"exit={proc.returncode} log={log_path.as_posix()}")
    tail = output.splitlines()[-5:]
    for line in tail:
        print(line)
    return proc.returncode


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="trio.py",
        description="Coordinate a small crew with hard role boundaries and circuit breakers.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Initialize a crew task directory.")
    p_init.add_argument("task_dir")
    p_init.add_argument("--goal", required=True)
    p_init.add_argument("--roles", default="env,impl,verify")
    p_init.add_argument("--max-rounds", type=int, default=3)
    p_init.add_argument("--own", action="append", default=[])
    p_init.add_argument("--verifier", default=None)
    p_init.set_defaults(func=cmd_init)

    p_handoff = sub.add_parser("handoff", help="Validate and record a handoff note.")
    p_handoff.add_argument("task_dir")
    p_handoff.add_argument("note_file", help="Path to handoff note, or '-' for stdin.")
    p_handoff.set_defaults(func=cmd_handoff)

    p_status = sub.add_parser("status", help="Show a short crew status summary.")
    p_status.add_argument("task_dir")
    p_status.set_defaults(func=cmd_status)

    p_resume = sub.add_parser("resume", help="Reopen a BLOCKED or DONE crew after human decision.")
    p_resume.add_argument("task_dir")
    p_resume.add_argument("--note", required=True)
    p_resume.set_defaults(func=cmd_resume)

    p_run = sub.add_parser("run", help="Run a command, save full log, print only exit code + tail.")
    p_run.add_argument("task_dir")
    p_run.add_argument("name")
    p_run.add_argument("cmd", nargs=argparse.REMAINDER)
    p_run.set_defaults(func=cmd_run)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
