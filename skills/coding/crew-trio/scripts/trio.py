#!/usr/bin/env python3
"""Small-crew workflow coordinator with hard role boundaries and circuit breakers."""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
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
PREMISE_MARK_RE = re.compile(r"\b(verified|refuted)\b", re.IGNORECASE)
TODO_RE = re.compile(r"\b(TODO|FIXME|XXX)\b")
BARE_EXCEPT_RE = re.compile(r"^\s*except\s*:")
EXCEPT_PASS_RE = re.compile(r"^\s*except\s+Exception(?:\s+as\s+\w+)?\s*:\s*pass\b")
EXCEPT_HEAD_RE = re.compile(r"^\s*except\s+Exception(?:\s+as\s+\w+)?\s*:\s*$")
EMPTY_CATCH_RE = re.compile(r"catch\s*(?:\([^)]*\))?\s*\{\s*\}")
CATCH_OPEN_RE = re.compile(r"catch\s*(?:\([^)]*\))?\s*\{\s*$")
KEBAB_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
DONE_WHEN_HEADING_RE = re.compile(r"^##\s+Done\s+when\s*$", re.IGNORECASE)
HEADING_BOUNDARY_RE = re.compile(r"^#{1,2}\s+")
EMPTY_TREE_SHA = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
FINDING_STATUSES = {"open", "fixed", "wontfix"}
HUNK_PROXIMITY = 3

PRINCIPLES = [
    "Prove It Works",
    "Minimal Diff",
    "Subtract Before You Add",
    "Fix Root Causes",
    "Attack the Premise",
    "Pointers Not Logs",
]
PRINCIPLE_CANON = {p.lower(): p for p in PRINCIPLES}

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
    "principle": "principle",
    "原则": "principle",
    "deslop": "deslop",
    "去水": "deslop",
    "premises": "premises",
    "前提": "premises",
    "findings": "findings",
    "问题清单": "findings",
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
        "Own": ["accept.sh and reports/** (relative to task dir)."],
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
        "Cite one principle by name in every handoff; see SKILL.md Principles.\n\n"
        + section("Own", own_lines)
        + "\n"
        + section("Forbid", forbid_lines)
        + "\n"
        + section("Artifact", artifact_lines)
        + "\n"
        + section("Escalate", escalate_lines)
    )


ACCEPT_TEMPLATE = """#!/usr/bin/env bash
set -euo pipefail

# Encode goal.md "Done when" as deterministic checks. Exit 0 = PASS, non-zero = FAIL.
# Examples:
# 1. HTTP status code check:
#    test "$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8080/health)" = "200"
# 2. JSON schema/field check:
#    python3 -c "import json; d=json.load(open('out.json')); assert d['status']=='ok'"
# 3. Artifact exists and is non-empty:
#    test -s path/to/artifact.txt
# 4. CI run conclusion:
#    test "$(gh run view <id> --json conclusion -q .conclusion)" = "success"
# 5. End-to-end command exit code:
#    ./scripts/run_e2e.sh

echo "accept.sh not written yet: encode goal.md Done when as deterministic checks"
exit 1
"""


def cmd_init(args: argparse.Namespace) -> int:
    task_dir = Path(args.task_dir)
    if state_path(task_dir).exists():
        die(
            f"{state_path(task_dir)} already exists. Choose a new task directory "
            "or run `trio.py status` to inspect the existing crew."
        )
    if task_dir.resolve() == git_repo_root():
        # Snapshots leave the task dir out; at the repo root, state.json itself would show up as an undeclared change.
        die("the task directory cannot be the repository root. Use a subdirectory, e.g. `trio.py init .crew/<task>`.")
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
    for v in verifiers:
        if not own[v]:
            own[v] = ["accept.sh", "reports/**"]

    for sub in ("roles", "handoffs", "logs", "reports"):
        (task_dir / sub).mkdir(parents=True, exist_ok=True)

    accept_path = task_dir / "accept.sh"
    accept_path.write_text(ACCEPT_TEMPLATE, encoding="utf-8")
    accept_path.chmod(0o755)

    goal_md = (
        f"# Goal\n\n{goal_text}\n\n"
        "## Done when\n\n"
        "- [ ] (replace with checkable acceptance criteria)\n"
    )
    (task_dir / "goal.md").write_text(goal_md, encoding="utf-8")

    for role in roles:
        card = render_role_card(role, own[role])
        (task_dir / "roles" / f"{role}.md").write_text(card, encoding="utf-8")

    init_root = git_repo_root()
    init_base_tree = git_head_tree(init_root) if init_root else None
    diff_bases: dict[str, str] = {}
    if init_root is not None:
        init_snap = capture_tree_snapshot(task_dir, repo_root=init_root)
        if init_snap is None:
            die(
                f"failed to capture initial git tree snapshot for {init_root}; "
                "run `trio.py init` where git works."
            )
        diff_bases[str(init_root)] = init_snap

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
        "accept_sha": None,
        "accept_runs": [],
        "repo_root": str(init_root) if init_root else None,
        "base_tree": init_base_tree,
        "diff_bases": diff_bases,
        "snapshots": {},
        "findings_reports": {},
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


def resolve_existing_path(token: str, task_dir: Path) -> Path | None:
    p = Path(token)
    if p.is_absolute():
        return p if p.exists() else None
    if p.exists():
        return p
    cand = task_dir / p
    return cand if cand.exists() else None


def pointer_exists(token: str, task_dir: Path) -> bool:
    return resolve_existing_path(token, task_dir) is not None


def current_resume_epoch(state: dict) -> int:
    return sum(1 for h in state.get("history", []) if h.get("type") == "resume")


def snapshot_key(epoch: int, round_num: int) -> str:
    return f"{epoch}:{round_num}"


def normalize_ws(text: str) -> str:
    return " ".join(text.split())


def git_repo_root() -> Path | None:
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
    except OSError:
        return None
    if proc.returncode != 0:
        return None
    raw = proc.stdout.strip()
    return Path(raw).resolve() if raw else None


def git_head_tree(repo_root: Path) -> str:
    proc = subprocess.run(
        ["git", "rev-parse", "--verify", "HEAD^{tree}"],
        cwd=str(repo_root),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    return proc.stdout.strip() if proc.returncode == 0 and proc.stdout.strip() else EMPTY_TREE_SHA


def capture_tree_snapshot(task_dir: Path, repo_root: Path | None = None) -> str | None:
    if repo_root is None:
        repo_root = git_repo_root()
    if repo_root is None or not repo_root.is_dir():
        return None
    repo_root = repo_root.resolve()

    try:
        head_exists = (
            subprocess.run(
                ["git", "rev-parse", "--verify", "HEAD"],
                cwd=str(repo_root),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            ).returncode
            == 0
        )
    except OSError:
        return None

    with tempfile.TemporaryDirectory(prefix="trio-index-") as td:
        env = os.environ.copy()
        env["GIT_INDEX_FILE"] = str(Path(td) / "index")

        if head_exists:
            rt = subprocess.run(
                ["git", "read-tree", "HEAD"],
                cwd=str(repo_root),
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            if rt.returncode != 0:
                return None

        add = subprocess.run(
            ["git", "add", "-A"],
            cwd=str(repo_root),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        if add.returncode != 0:
            return None

        resolved_task = task_dir.resolve()
        if resolved_task != repo_root and resolved_task.is_relative_to(repo_root):
            rel_task = resolved_task.relative_to(repo_root).as_posix()
            subprocess.run(
                ["git", "rm", "-r", "--cached", "--ignore-unmatch", "--", rel_task],
                cwd=str(repo_root),
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )

        wt = subprocess.run(
            ["git", "write-tree"],
            cwd=str(repo_root),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        if wt.returncode != 0:
            return None
        return wt.stdout.strip() or None


def git_tree_exists(repo_root: Path, tree_sha: str) -> bool:
    try:
        proc = subprocess.run(
            ["git", "cat-file", "-t", tree_sha],
            cwd=str(repo_root),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
    except OSError:
        return False
    return proc.returncode == 0 and proc.stdout.strip() == "tree"


def git_diff_tree_paths(
    repo_root: Path, base_tree: str, target_tree: str
) -> tuple[list[str] | None, str | None]:
    try:
        proc = subprocess.run(
            ["git", "diff", "--no-renames", "--name-only", "-z", base_tree, target_tree],
            cwd=str(repo_root),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
    except OSError as exc:
        return None, str(exc)
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace").strip()
        return None, err or "git diff --name-only failed"
    paths: list[str] = []
    for raw in proc.stdout.split(b"\x00"):
        if not raw:
            continue
        norm = normalize_touched_path(raw.decode("utf-8", errors="replace"))
        if norm:
            paths.append(norm)
    return paths, None


def compute_tree_diff(repo_root: Path, base_tree: str, target_tree: str) -> tuple[dict | None, str | None]:
    names_proc = subprocess.run(
        ["git", "-c", "core.quotePath=false", "diff", "--no-renames", "--name-only", base_tree, target_tree],
        cwd=str(repo_root),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    if names_proc.returncode != 0:
        return None, names_proc.stderr.strip() or "git diff --name-only failed"

    diff_u0 = subprocess.run(
        ["git", "-c", "core.quotePath=false", "diff", "--no-renames", "-U0", base_tree, target_tree],
        cwd=str(repo_root),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    if diff_u0.returncode != 0:
        return None, diff_u0.stderr.strip() or "git diff -U0 failed"

    changed_sorted = [normalize_touched_path(line) for line in names_proc.stdout.splitlines() if line.strip()]
    changed_set = set(changed_sorted)

    hunks: dict[str, list[tuple[int, int]]] = {}
    old_file: str | None = None
    cur_file: str | None = None
    is_deleted = False
    in_header = False  # an added line `++ x` prints as `+++ x`; only lines before the first hunk are file headers

    for line in diff_u0.stdout.splitlines():
        if line.startswith("diff --git "):
            old_file = None
            cur_file = None
            is_deleted = False
            in_header = True
        elif in_header and line.startswith("--- "):
            raw = line[4:].strip()
            if raw == "/dev/null":
                old_file = None
            else:
                old_file = normalize_touched_path(raw[2:] if raw.startswith("a/") else raw)
        elif in_header and line.startswith("+++ "):
            raw = line[4:].strip()
            if raw == "/dev/null":
                is_deleted = True
                cur_file = old_file
            else:
                is_deleted = False
                cur_file = normalize_touched_path(raw[2:] if raw.startswith("b/") else raw)
        elif line.startswith("@@ ") and cur_file is not None:
            in_header = False
            m = HUNK_RE.match(line)
            if not m:
                continue
            old_start = int(m.group(1))
            old_count = int(m.group(2)) if m.group(2) is not None else 1
            new_start = int(m.group(3))
            new_count = int(m.group(4)) if m.group(4) is not None else 1
            if is_deleted:
                lo = max(1, old_start)
                hi = max(lo, old_start + max(old_count, 1) - 1)
            elif new_count == 0:
                anchor = max(1, new_start)
                lo, hi = anchor, anchor
            else:
                lo = max(1, new_start)
                hi = lo + new_count - 1
            hunks.setdefault(cur_file, []).append((lo, hi))

    for fpath in changed_set:
        if fpath not in hunks:
            hunks[fpath] = [(1, 1)]

    return {"changed_files": changed_set, "changed_files_sorted": changed_sorted, "hunks": hunks}, None


def extract_done_when(task_dir: Path, state: dict) -> str:
    goal_file = task_dir / state.get("goal_file", "goal.md")
    if not goal_file.is_file():
        return ""
    lines = goal_file.read_text(encoding="utf-8", errors="replace").splitlines()
    in_section = False
    collected: list[str] = []
    for line in lines:
        if not in_section:
            if DONE_WHEN_HEADING_RE.match(line.strip()):
                in_section = True
            continue
        if HEADING_BOUNDARY_RE.match(line):
            break
        collected.append(line)
    return "\n".join(collected)


def validate_findings_report(
    findings_val: str, state: dict, task_dir: Path, epoch: int
) -> tuple[list[dict], str | None]:
    cur_round = state["round"]
    expected_name = f"findings-r{cur_round}.json"
    findings_path = resolve_existing_path(findings_val, task_dir) if findings_val else None
    if (
        not findings_val
        or findings_path is None
        or not findings_path.is_file()
        or findings_path.name != expected_name
    ):
        die(
            f"verifier FAIL requires `Findings: reports/{expected_name}` pointing to an existing "
            f"JSON findings report for round {cur_round}."
        )

    try:
        data = json.loads(findings_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        die(f"invalid JSON in {findings_path}: {exc}")

    if not isinstance(data, dict) or not isinstance(data.get("findings"), list):
        die(f"{findings_path}: top-level JSON must be an object with a 'findings' list.")

    deferred = data.get("deferred")
    if deferred is not None:
        if not isinstance(deferred, list):
            die(f"{findings_path}: 'deferred' must be a list when present.")
        for idx, item in enumerate(deferred, start=1):
            if (
                not isinstance(item, dict)
                or not isinstance(item.get("file"), str)
                or not item["file"].strip()
                or not isinstance(item.get("summary"), str)
                or not item["summary"].strip()
            ):
                die(f"{findings_path}: deferred[{idx}] must have non-empty string 'file' and 'summary'.")

    normalized: list[dict] = []
    seen_ids: set[str] = set()
    open_by_class: dict[str, str] = {}

    for idx, raw in enumerate(data["findings"], start=1):
        if not isinstance(raw, dict):
            die(f"{findings_path}: finding #{idx} must be a JSON object.")

        fid = raw.get("id")
        if not isinstance(fid, str) or not fid.strip():
            die(f"{findings_path}: finding #{idx} is missing a non-empty string 'id'.")
        fid = fid.strip()
        if fid in seen_ids:
            die(f"{findings_path}: duplicate finding id '{fid}'. Every finding id must be unique.")
        seen_ids.add(fid)

        fclass = raw.get("class")
        if not isinstance(fclass, str) or not fclass.strip():
            die(f"{findings_path}: finding '{fid}' is missing a non-empty string 'class'.")
        fclass = fclass.strip()
        if not KEBAB_RE.match(fclass):
            die(
                f"{findings_path}: finding '{fid}' has invalid class '{fclass}'. "
                "Use kebab-case (e.g. 'missing-null-check')."
            )

        fstatus = raw.get("status")
        if not isinstance(fstatus, str) or fstatus not in FINDING_STATUSES:
            die(
                f"{findings_path}: finding '{fid}' has invalid status '{fstatus}'. "
                "Use one of: open, fixed, wontfix."
            )

        summary = raw.get("summary")
        if not isinstance(summary, str) or not summary.strip():
            die(f"{findings_path}: finding '{fid}' is missing a non-empty string 'summary'.")

        evidence = raw.get("evidence")
        if not isinstance(evidence, str) or not evidence.strip():
            die(f"{findings_path}: finding '{fid}' is missing a non-empty string 'evidence'.")

        raw_instances = raw.get("instances")
        if not isinstance(raw_instances, list) or not raw_instances:
            die(f"{findings_path}: finding '{fid}' must have at least one item in 'instances'.")

        instances: list[dict] = []
        for j, inst in enumerate(raw_instances, start=1):
            if not isinstance(inst, dict):
                die(f"{findings_path}: finding '{fid}' instance #{j} must be an object with 'file' and 'line'.")
            ifile = inst.get("file")
            iline = inst.get("line")
            if not isinstance(ifile, str) or not ifile.strip():
                die(f"{findings_path}: finding '{fid}' instance #{j} must have a non-empty string 'file'.")
            if isinstance(iline, bool) or not isinstance(iline, int) or iline < 1:
                die(f"{findings_path}: finding '{fid}' instance #{j} must have integer 'line' >= 1.")
            instances.append({"file": normalize_touched_path(ifile), "line": iline})

        blocks_goal = raw.get("blocks_goal")
        if blocks_goal is not None and not isinstance(blocks_goal, str):
            die(f"{findings_path}: finding '{fid}' 'blocks_goal' must be a string when present.")

        if fstatus == "open":
            if fclass in open_by_class:
                die(
                    f"{findings_path}: multiple open findings share class '{fclass}' "
                    f"({open_by_class[fclass]}, {fid}); merge the instances into one finding."
                )
            open_by_class[fclass] = fid

        entry: dict = {
            "id": fid,
            "class": fclass,
            "status": fstatus,
            "summary": summary.strip(),
            "instances": instances,
            "evidence": evidence.strip(),
        }
        if isinstance(blocks_goal, str) and blocks_goal.strip():
            entry["blocks_goal"] = blocks_goal.strip()
        normalized.append(entry)

    if not open_by_class:
        die(f"{findings_path}: verifier FAIL requires at least one finding with status 'open'.")

    notice: str | None = None
    if cur_round >= 2:
        reports_map = state.get("findings_reports", {})
        prev_report = reports_map.get(snapshot_key(epoch, cur_round - 1), [])
        prev_by_id = {item["id"]: item for item in prev_report}
        cur_by_id = {item["id"]: item for item in normalized}

        missing = [pid for pid in prev_by_id if pid not in cur_by_id]
        if missing:
            die(
                f"{findings_path}: round {cur_round} is missing finding id(s) from round {cur_round - 1}: "
                f"{', '.join(missing)}. Carry every previous finding forward with status open, fixed, or wontfix."
            )

        latest_by_id: dict[str, dict] = {}
        files_by_id: dict[str, set[str]] = {}
        for r_old in range(1, cur_round):
            for item in reports_map.get(snapshot_key(epoch, r_old), []):
                oid = item["id"]
                latest_by_id[oid] = item
                files_by_id.setdefault(oid, set()).update(inst["file"] for inst in item.get("instances", []))

        closed_earlier: dict[str, dict] = {}
        for oid, item in latest_by_id.items():
            if item.get("status") in ("fixed", "wontfix"):
                closed_earlier[oid] = {
                    "id": oid,
                    "class": item["class"],
                    "status": item["status"],
                    "files": files_by_id.get(oid, set()),
                }

        snapshots = state.get("snapshots", {})
        prev_tree = snapshots.get(snapshot_key(epoch, cur_round - 1))
        cur_tree = snapshots.get(snapshot_key(epoch, cur_round))
        repo_root = git_repo_root()

        diff_info: dict | None = None
        if repo_root is None or prev_tree is None or cur_tree is None:
            notice = "incremental review check is off (missing git repo or snapshot); skipping diff-based findings checks."
        else:
            diff_info, err = compute_tree_diff(repo_root, prev_tree, cur_tree)
            if diff_info is None:
                notice = f"incremental review check is off (git diff failed: {err}); skipping diff-based findings checks."

        if diff_info is not None:
            changed_files: set[str] = diff_info["changed_files"]
            hunks: dict[str, list[tuple[int, int]]] = diff_info["hunks"]
            done_when_norm = normalize_ws(extract_done_when(task_dir, state))

            for item in normalized:
                if item["status"] == "open":
                    fid = item["id"]
                    if fid in closed_earlier:
                        cf = closed_earlier[fid]
                        if not any(fn in changed_files for fn in cf["files"]):
                            die(
                                f"{findings_path}: finding '{fid}' was {cf['status']} in an earlier round "
                                f"and none of its instance files ({', '.join(sorted(cf['files']))}) changed "
                                "in this round's incremental diff; do not re-raise closed findings."
                            )
                    elif fid not in prev_by_id:
                        cur_files = {inst["file"] for inst in item["instances"]}
                        for cf in closed_earlier.values():
                            if cf["class"] == item["class"]:
                                overlap = cur_files & cf["files"]
                                if overlap and not any(fn in changed_files for fn in overlap):
                                    die(
                                        f"{findings_path}: finding '{fid}' re-raises closed ({cf['status']}) "
                                        f"finding '{cf['id']}' (same class '{item['class']}' on "
                                        f"{', '.join(sorted(overlap))}) without touching those files in this "
                                        "round's incremental diff."
                                    )

            for item in normalized:
                fid = item["id"]
                if fid in prev_by_id:
                    continue
                in_scope = False
                for inst in item["instances"]:
                    fn = inst["file"]
                    ln = inst["line"]
                    if fn in changed_files:
                        for lo, hi in hunks.get(fn, []):
                            if max(1, lo - HUNK_PROXIMITY) <= ln <= hi + HUNK_PROXIMITY:
                                in_scope = True
                                break
                    if in_scope:
                        break
                if in_scope:
                    continue

                bg = normalize_ws(item.get("blocks_goal", ""))
                if bg and done_when_norm and bg in done_when_norm:
                    continue
                if bg:
                    die(
                        f"{findings_path}: new finding '{fid}' is outside round {cur_round}'s incremental diff "
                        "and its blocks_goal text does not appear verbatim in goal.md's `## Done when` section; "
                        "put it in `deferred`, it does not hold this goal back."
                    )
                die(
                    f"{findings_path}: new finding '{fid}' in round {cur_round} has no instance within "
                    f"{HUNK_PROXIMITY} lines of a changed hunk in the incremental diff; "
                    "put it in `deferred`, it does not hold this goal back."
                )

    return normalized, notice


def fails_since_resume(state: dict) -> int:
    count = 0
    for entry in reversed(state.get("history", [])):
        if entry.get("type") == "resume":
            break
        if entry.get("status") == "FAIL":
            count += 1
    return count


def parse_principle(raw: str) -> str:
    parts = re.split(r"\s*[-—–]\s*", raw.strip(), maxsplit=1)
    name = parts[0].strip()
    canon = PRINCIPLE_CANON.get(name.lower())
    if canon is None:
        die(
            f"unknown principle '{name}'. "
            f"Use one of: {', '.join(PRINCIPLES)}."
        )
    if len(parts) < 2 or not parts[1].strip():
        die(
            f"Principle '{canon}' must include a one-sentence reason: "
            f"`Principle: {canon} - <one sentence>`."
        )
    return canon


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


def touched_entry_matches(entry: str, path: str) -> bool:
    if entry == path:
        return True
    if entry.endswith("/"):
        return path.startswith(entry) or fnmatch.fnmatch(path, entry + "*")
    return fnmatch.fnmatch(path, entry)


def format_path_list(paths: list[str], cap: int = 10) -> str:
    shown = paths[:cap]
    out = ", ".join(shown)
    extra = len(paths) - cap
    if extra > 0:
        out += f" ... and {extra} more"
    return out


def suggest_touched_value(actual: list[str]) -> str:
    if not actual:
        return ""
    budget = MAX_LINE_LEN - len("Touched: ")
    joined = ", ".join(actual)
    if len(joined) <= budget:
        return joined

    dirs: list[str] = []
    seen_dirs: set[str] = set()
    for p in actual:
        key = f"{p.rsplit('/', 1)[0]}/" if "/" in p else p
        if key not in seen_dirs:
            seen_dirs.add(key)
            dirs.append(key)
    joined_dirs = ", ".join(dirs)
    if len(joined_dirs) <= budget:
        return joined_dirs

    tops: list[str] = []
    seen_tops: set[str] = set()
    for p in actual:
        key = f"{p.split('/', 1)[0]}/**" if "/" in p else p
        if key not in seen_tops:
            seen_tops.add(key)
            tops.append(key)
    return ", ".join(tops)


def is_exempt_touched_entry(entry: str, task_dir: Path, repo_root: Path) -> bool:
    resolved_task = task_dir.resolve()
    resolved_repo = repo_root.resolve()

    m_glob = re.search(r"[*?\[\]]", entry)
    prefix = entry[: m_glob.start()].rstrip("/") if m_glob else (entry.rstrip("/") or entry)

    if prefix:
        p = Path(prefix)
        if p.is_absolute():
            rp = p.resolve()
            if rp == resolved_task or rp.is_relative_to(resolved_task):
                return True
            if not (rp == resolved_repo or rp.is_relative_to(resolved_repo)):
                return True
        else:
            rp_repo = (resolved_repo / p).resolve()
            if rp_repo == resolved_task or rp_repo.is_relative_to(resolved_task):
                return True
            if not (rp_repo == resolved_repo or rp_repo.is_relative_to(resolved_repo)):
                return True
            if resolved_task != resolved_repo:
                cand_task = (resolved_task / p).resolve()
                if (
                    (cand_task == resolved_task or cand_task.is_relative_to(resolved_task))
                    and cand_task.exists()
                    and not rp_repo.exists()
                ):
                    return True
            cand_cwd = (Path.cwd() / p).resolve()
            if cand_cwd.exists() and not (
                cand_cwd == resolved_repo or cand_cwd.is_relative_to(resolved_repo)
            ):
                return True

    ignore_arg: str | None = None
    if Path(entry).is_absolute():
        rp_abs = Path(entry).resolve()
        if rp_abs.is_relative_to(resolved_repo):
            ignore_arg = rp_abs.relative_to(resolved_repo).as_posix()
    else:
        ignore_arg = entry

    if ignore_arg:
        try:
            proc = subprocess.run(
                ["git", "check-ignore", "-q", "--", ignore_arg],
                cwd=str(resolved_repo),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            if proc.returncode == 0:
                return True
        except OSError:
            pass

    return False


def check_handoff_diff(
    task_dir: Path,
    state: dict,
    sender: str,
    touched: list[str],
    own_map: dict[str, list[str]],
) -> dict:
    task_in_git = bool(state.get("repo_root")) or bool(state.get("base_tree")) or bool(state.get("diff_bases"))
    cwd_root = git_repo_root()
    effective_root = cwd_root
    if effective_root is None and state.get("repo_root"):
        effective_root = Path(state["repo_root"]).resolve()

    if effective_root is None:
        if task_in_git:
            die(
                "task was initialized in git, but git cannot take a snapshot from this environment. "
                "Run the handoff where git works."
            )
        return {
            "diff_checked": False,
            "actual": [],
            "repo_root": None,
            "captured_tree": None,
            "snapshot_taken": True,
            "record_baseline": False,
            "notice": "git diff check is off (not in a git repository); using self-reported Touched.",
        }

    captured_tree = capture_tree_snapshot(task_dir, repo_root=effective_root)
    if captured_tree is None:
        die(
            f"failed to capture git tree snapshot for {effective_root}; "
            "run the handoff where git works."
        )

    if "diff_bases" not in state:
        return {
            "diff_checked": False,
            "actual": [],
            "repo_root": effective_root,
            "captured_tree": captured_tree,
            "snapshot_taken": True,
            "record_baseline": True,
            "notice": (
                f"no diff_bases in state.json; recording baseline for {effective_root} "
                "and starting git diff checks from this handoff."
            ),
        }

    diff_bases: dict[str, str] = state.get("diff_bases") or {}
    root_key = str(effective_root)
    actual: list[str]

    if root_key in diff_bases:
        base_tree = diff_bases[root_key]
        paths, err = git_diff_tree_paths(effective_root, base_tree, captured_tree)
        if paths is None:
            die(
                f"git diff against recorded baseline '{base_tree}' failed ({err}). "
                f"A human can reset the baseline with `trio.py baseline {task_dir} --note \"<reason>\"`."
            )
        actual = paths
    else:
        candidates: list[str] = []
        if state.get("base_tree") and state["base_tree"] != EMPTY_TREE_SHA:
            candidates.append(state["base_tree"])
        for t in diff_bases.values():
            if t and t != EMPTY_TREE_SHA and t not in candidates:
                candidates.append(t)
        readable = [t for t in candidates if git_tree_exists(effective_root, t)]
        if not readable:
            return {
                "diff_checked": False,
                "actual": [],
                "repo_root": effective_root,
                "captured_tree": captured_tree,
                "snapshot_taken": True,
                "record_baseline": True,
                "notice": (
                    f"no diff baseline for {effective_root}; recording baseline "
                    "and starting git diff checks from this handoff."
                ),
            }
        diff_sets: list[set[str]] = []
        for ref_tree in readable:
            paths, err = git_diff_tree_paths(effective_root, ref_tree, captured_tree)
            if paths is None:
                die(
                    f"git diff against recorded baseline '{ref_tree}' failed ({err}). "
                    f"A human can reset the baseline with `trio.py baseline {task_dir} --note \"<reason>\"`."
                )
            diff_sets.append(set(paths))
        actual = sorted(set.intersection(*diff_sets))

    baseline_hint = (
        "If this came from a human edit, an upstream merge, or another role working in parallel, "
        f"a human can run `trio.py baseline {task_dir} --note \"<reason>\"`."
    )

    sender_globs = own_map.get(sender, [])
    own_violations: list[tuple[str, list[str]]] = []
    for p in actual:
        if sender_globs:
            if not any(fnmatch.fnmatch(p, pat) for pat in sender_globs):
                owners = find_owner_roles(p, own_map, exclude=sender)
                own_violations.append((p, owners))
        else:
            other_owners = [
                r for r in find_owner_roles(p, own_map, exclude=sender) if not is_verifier(r, state)
            ]
            if other_owners:
                own_violations.append((p, other_owners))

    if own_violations:
        bad_paths = [p for p, _ in own_violations]
        owners_agg = sorted({r for _, owners in own_violations for r in owners})
        owner_str = ", ".join(owners_agg) if owners_agg else "human"
        globs_str = ", ".join(sender_globs) if sender_globs else "(none)"
        die(
            f"real git diff contains path(s) outside {sender}'s Own boundary "
            f"({sender} owns {globs_str}; owning role(s): {owner_str}): "
            f"{format_path_list(bad_paths)}. "
            "Revert or gitignore generated files, declare only your changes, or have the owning role make the change. "
            f"{baseline_hint}"
        )

    missing = [p for p in actual if not any(touched_entry_matches(entry, p) for entry in touched)]
    if missing:
        suggested = suggest_touched_value(actual)
        die(
            f"real git diff contains undeclared path(s) not covered by Touched: "
            f"{format_path_list(missing)}. "
            f"Declare them (`Touched: {suggested}`), revert or gitignore generated files, "
            "or have the owning role make the change. "
            f"{baseline_hint}"
        )

    unbacked = [
        entry
        for entry in touched
        if not any(touched_entry_matches(entry, p) for p in actual)
        and not is_exempt_touched_entry(entry, task_dir, effective_root)
    ]
    if unbacked:
        die(
            f"Touched entry/entries have no actual change in the real git diff since the previous handoff: "
            f"{format_path_list(unbacked)}. "
            "Declare only paths you actually changed, revert or gitignore generated files, "
            "or have the owning role make the change. "
            f"{baseline_hint}"
        )

    return {
        "diff_checked": True,
        "actual": actual,
        "repo_root": effective_root,
        "captured_tree": captured_tree,
        "snapshot_taken": True,
        "record_baseline": True,
        "notice": None,
    }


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
                "Use labeled lines: Principle:, Conclusion:, Pointers:, Evidence:, Touched:, Deslop:, Premises:, Findings:, Next:."
            )

        label_key = LABEL_MAP.get(m_field.group("label").strip().lower())
        if label_key is None:
            die(
                f"unknown field '{m_field.group('label').strip()}' on line {line_no}. "
                "Allowed fields: Principle, Conclusion, Pointers, Evidence, Touched, Deslop, Premises, Findings, Next."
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

    principle: str | None = None
    if status != "BLOCKED":
        if not fields.get("principle"):
            die(
                "missing or empty required field 'Principle'. "
                f"Add `Principle: <Name> - <one sentence>` using one of: {', '.join(PRINCIPLES)}."
            )
        principle = parse_principle(fields["principle"])
    elif fields.get("principle"):
        principle = parse_principle(fields["principle"])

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
        "principle": principle,
        "conclusion": fields["conclusion"],
        "pointers": pointers,
        "evidence": evidence,
        "touched": touched,
        "deslop": fields.get("deslop", ""),
        "premises": fields.get("premises", ""),
        "findings": fields.get("findings", ""),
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

    diff_res: dict = {
        "diff_checked": False,
        "actual": [],
        "repo_root": None,
        "captured_tree": None,
        "snapshot_taken": False,
        "record_baseline": False,
        "notice": None,
    }
    if h_status != "BLOCKED" and sender != "human":
        diff_res = check_handoff_diff(task_dir, state, sender, parsed["touched"], own_map)

    epoch = current_resume_epoch(state)
    round_runs = [r for r in state.get("accept_runs", []) if r.get("epoch", 0) == epoch]
    if is_verifier(sender, state) and h_status == "READY" and receiver == "human":
        latest = round_runs[-1] if round_runs else None
        if (
            latest is None
            or latest.get("round") != state["round"]
            or latest.get("passed") is not True
            or state.get("accept_sha") is None
            or latest.get("sha") != state.get("accept_sha")
        ):
            die(
                "verifier READY -> human requires a passing accept run in the current round "
                f"using the locked accept.sh. Run `trio.py accept {task_dir}` first."
            )
    validated_findings: list[dict] | None = None
    findings_notice: str | None = None
    if is_verifier(sender, state) and h_status == "FAIL":
        if not any(r.get("round") == state["round"] for r in round_runs):
            die(
                "verifier FAIL requires an accept run in the current round. "
                f"Run `trio.py accept {task_dir}` first (the script decides pass/fail; you interpret failures)."
            )
        validated_findings, findings_notice = validate_findings_report(
            parsed["findings"], state, task_dir, epoch
        )

    if h_status == "READY" and is_verifier(receiver, state) and not is_verifier(sender, state):
        deslop_val = parsed["deslop"]
        deslop_path = resolve_existing_path(deslop_val, task_dir) if deslop_val else None
        expected_prefix = f"deslop-r{state['round']}"
        if not deslop_val or deslop_path is None or not deslop_path.is_file() or not deslop_path.name.startswith(expected_prefix):
            die(
                f"READY handoff to verifier requires `Deslop: <path>` pointing to an existing "
                f"`{expected_prefix}*` report. Run `trio.py deslop {task_dir}`, remove slop "
                "(redundant comments, over-defensive code, dead code, needless abstraction; "
                "Minimal Diff, Subtract Before You Add), then hand off."
            )

    if fails_since_resume(state) >= 2 and h_status != "BLOCKED" and not is_verifier(sender, state):
        prem_val = parsed["premises"]
        prem_path = resolve_existing_path(prem_val, task_dir) if prem_val else None
        prem_ok = False
        if prem_path is not None and prem_path.is_file():
            prem_ok = any(
                PREMISE_MARK_RE.search(line)
                for line in prem_path.read_text(encoding="utf-8", errors="replace").splitlines()
            )
        if not prem_ok or parsed["principle"] != "Attack the Premise":
            die(
                "after 2+ FAILs since the last resume, non-BLOCKED handoffs require "
                f"`Premises: <path>` (write reports/premises-r{state['round']}.md with assumptions marked "
                "verified or refuted with evidence) and `Principle: Attack the Premise - <one sentence>`."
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

    if diff_res["record_baseline"] and diff_res["repo_root"] is not None and diff_res["captured_tree"] is not None:
        state.setdefault("diff_bases", {})[str(diff_res["repo_root"])] = diff_res["captured_tree"]
        if "repo_root" not in state:
            state["repo_root"] = str(diff_res["repo_root"])

    if h_status == "READY" and is_verifier(receiver, state) and not is_verifier(sender, state):
        review_snap = (
            diff_res["captured_tree"]
            if diff_res["snapshot_taken"]
            else capture_tree_snapshot(task_dir)
        )
        state.setdefault("snapshots", {})[snapshot_key(epoch, parsed["round"])] = review_snap

    if validated_findings is not None:
        state.setdefault("findings_reports", {})[snapshot_key(epoch, parsed["round"])] = validated_findings

    touches: dict[str, list[str]] = state.setdefault("touches", {})
    blocked_reason: str | None = None
    touch_paths = diff_res["actual"] if diff_res["diff_checked"] else parsed["touched"]
    for rel_file in touch_paths:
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
    if diff_res["notice"]:
        print(f"trio: notice: {diff_res['notice']}")
    if findings_notice:
        print(f"trio: notice: {findings_notice}")
    if state["status"] == "BLOCKED":
        print(
            "\nSTOP: crew is now BLOCKED — ask the human before taking any further action.\n"
            f"Reason: {state['blocked_reason']}\n"
            f"After the human decides, run: trio.py resume {task_dir} --note \"<decision>\"\n"
        )
        return 3
    if h_status == "FAIL" and fails_since_resume(state) == 2:
        print(
            "\nAttack the Premise: do not patch the previous approach again. "
            f"Before the next handoff, write reports/premises-r{state['round']}.md "
            "listing the assumptions the failed attempts shared, each marked verified or refuted "
            "with evidence, then propose a new approach."
        )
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


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def cmd_accept(args: argparse.Namespace) -> int:
    task_dir = Path(args.task_dir)
    state = load_state(task_dir)
    script = task_dir / "accept.sh"
    if not script.is_file():
        die(f"missing {script}. Create accept.sh encoding goal.md Done when before running accept.")

    sha = file_sha256(script)
    locked = state.get("accept_sha")
    if locked is None:
        state["accept_sha"] = sha
    elif locked != sha:
        die(
            "accept.sh changed after it was locked; acceptance criteria must not drift. "
            f"A human can run `trio.py relock {task_dir} --note TEXT`"
        )

    cmd = [str(script.resolve())] if os.access(script, os.X_OK) else ["bash", str(script.resolve())]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    output = proc.stdout or ""
    logs_dir = task_dir / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    log_path = logs_dir / f"accept-r{state['round']}.log"
    log_path.write_text(output, encoding="utf-8")

    passed = proc.returncode == 0
    state.setdefault("accept_runs", []).append(
        {
            "round": state["round"],
            "passed": passed,
            "exit_code": proc.returncode,
            "log": log_path.as_posix(),
            "sha": sha,
            "ts": utc_now(),
            "epoch": current_resume_epoch(state),
        }
    )
    save_state(task_dir, state)

    verdict = "PASS" if passed else "FAIL"
    print(f"{verdict} exit={proc.returncode} log={log_path.as_posix()}")
    for line in output.splitlines()[-5:]:
        print(line)
    return proc.returncode


def cmd_relock(args: argparse.Namespace) -> int:
    task_dir = Path(args.task_dir)
    state = load_state(task_dir)
    note = args.note.strip()
    if not note:
        die("--note cannot be empty. Explain why accept.sh is being relocked.")
    script = task_dir / "accept.sh"
    if not script.is_file():
        die(f"missing {script}.")

    sha = file_sha256(script)
    state["accept_sha"] = sha
    state["history"].append(
        {
            "type": "relock",
            "from": "human",
            "note": note,
            "sha": sha,
            "ts": utc_now(),
        }
    )
    save_state(task_dir, state)
    print(f"trio: relocked accept.sh (sha256={sha[:12]}...)")
    return 0


def cmd_baseline(args: argparse.Namespace) -> int:
    task_dir = Path(args.task_dir)
    state = load_state(task_dir)
    note = args.note.strip()
    if not note:
        die("--note cannot be empty. Explain why the diff baseline is being updated.")

    repo_root = git_repo_root()
    if repo_root is None and state.get("repo_root"):
        repo_root = Path(state["repo_root"]).resolve()
    if repo_root is None:
        die(
            "not inside a git repository and task has no recorded repo_root; "
            "run `trio.py baseline` from the repository."
        )

    tree = capture_tree_snapshot(task_dir, repo_root=repo_root)
    if tree is None:
        die(
            f"failed to capture git tree snapshot for {repo_root}; "
            "run `trio.py baseline` where git works."
        )

    state.setdefault("diff_bases", {})[str(repo_root)] = tree
    if not state.get("repo_root"):
        state["repo_root"] = str(repo_root)
    state["history"].append(
        {
            "type": "baseline",
            "from": "human",
            "note": note,
            "tree": tree,
            "ts": utc_now(),
        }
    )
    save_state(task_dir, state)
    print(f"trio: updated diff baseline for {repo_root} (tree={tree[:12]}...)")
    return 0


def comment_body(line: str) -> str | None:
    s = line.strip()
    if s.startswith("#!"):
        return None
    for prefix in ("//", "/*", "--", "#"):
        if s.startswith(prefix):
            body = s[len(prefix):].strip()
            if prefix == "/*" and body.endswith("*/"):
                body = body[:-2].strip()
            return body
    return None


def analyze_added_lines(path: str, added: int, removed: int, lines: list[str]) -> list[str]:
    flags: list[str] = []
    comment_count = 0
    for idx, line in enumerate(lines):
        body = comment_body(line)
        if body is not None:
            comment_count += 1
            if body.endswith((";", ")")) or "= " in body:
                flags.append(f"- `{path}`: commented-out code: `{line.strip()[:80]}`")
        if TODO_RE.search(line):
            flags.append(f"- `{path}`: TODO/FIXME/XXX marker: `{line.strip()[:80]}`")
        if BARE_EXCEPT_RE.match(line):
            flags.append(f"- `{path}`: bare except: `{line.strip()[:80]}`")
        elif EXCEPT_PASS_RE.match(line):
            flags.append(f"- `{path}`: except Exception: pass: `{line.strip()[:80]}`")
        elif EXCEPT_HEAD_RE.match(line) and idx + 1 < len(lines) and lines[idx + 1].strip() == "pass":
            flags.append(f"- `{path}`: except Exception: pass: `{line.strip()[:80]}`")
        if EMPTY_CATCH_RE.search(line):
            flags.append(f"- `{path}`: empty catch block: `{line.strip()[:80]}`")
        elif CATCH_OPEN_RE.search(line) and idx + 1 < len(lines) and lines[idx + 1].strip() == "}":
            flags.append(f"- `{path}`: empty catch block: `{line.strip()[:80]}`")

    if added > 0 and comment_count / added > 0.30:
        pct = int(round(comment_count * 100 / added))
        flags.append(f"- `{path}`: comment-only added lines {comment_count}/{added} ({pct}% > 30%)")
    if removed > 0 and added > 3 * removed:
        flags.append(f"- `{path}`: patch piling (+{added} / -{removed} > 3x removed)")
    return flags


def cmd_deslop(args: argparse.Namespace) -> int:
    task_dir = Path(args.task_dir)
    state = load_state(task_dir)
    base = args.base

    check = subprocess.run(
        ["git", "rev-parse", "--is-inside-work-tree"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    if check.returncode != 0:
        die("not inside a git repository; run `trio.py deslop` from inside the repo.")

    numstat = subprocess.run(
        ["git", "diff", "--numstat", base],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    if numstat.returncode != 0:
        die(f"git diff --numstat {base} failed: {numstat.stderr.strip()}")

    diff_u0 = subprocess.run(
        ["git", "diff", "-U0", base],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    if diff_u0.returncode != 0:
        die(f"git diff -U0 {base} failed: {diff_u0.stderr.strip()}")

    untracked = subprocess.run(
        ["git", "ls-files", "--others", "--exclude-standard"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )

    stats: dict[str, tuple[int, int]] = {}
    for line in numstat.stdout.splitlines():
        parts = line.split("\t", 2)
        if len(parts) != 3:
            continue
        add_s, rem_s, fpath = parts
        add_n = 0 if add_s == "-" else int(add_s)
        rem_n = 0 if rem_s == "-" else int(rem_s)
        stats[fpath] = (add_n, rem_n)

    added_lines: dict[str, list[str]] = {}
    current_file: str | None = None
    for line in diff_u0.stdout.splitlines():
        if line.startswith("+++ "):
            target = line[4:].strip()
            if target == "/dev/null":
                current_file = None
            elif target.startswith("b/"):
                current_file = target[2:]
            else:
                current_file = target
            if current_file is not None:
                added_lines.setdefault(current_file, [])
        elif line.startswith("+") and not line.startswith("+++ ") and current_file is not None:
            added_lines.setdefault(current_file, []).append(line[1:])

    for raw in untracked.stdout.splitlines():
        fpath = raw.strip()
        if not fpath:
            continue
        p = Path(fpath)
        if not p.is_file():
            continue
        lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
        stats[fpath] = (len(lines), 0)
        added_lines[fpath] = lines

    total_add = sum(a for a, _ in stats.values())
    total_rem = sum(r for _, r in stats.values())
    net = total_add - total_rem

    all_flags: list[str] = []
    rows: list[str] = []
    for fpath in sorted(stats.keys()):
        add_n, rem_n = stats[fpath]
        rows.append(f"| `{fpath}` | +{add_n} | -{rem_n} | {add_n - rem_n:+d} |")
        all_flags.extend(analyze_added_lines(fpath, add_n, rem_n, added_lines.get(fpath, [])))

    logs_dir = task_dir / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    report_path = logs_dir / f"deslop-r{state['round']}.md"

    report_lines = [
        f"# Deslop Report (Round {state['round']})",
        "",
        f"Base: `{base}` | Files: {len(stats)} | +{total_add} / -{total_rem} | Net: {net:+d}",
        "",
        "## Diff Summary",
        "",
        "| File | Added | Removed | Net |",
        "| --- | ---: | ---: | ---: |",
    ]
    report_lines.extend(rows if rows else ["| (no changes) | +0 | -0 | +0 |"])
    report_lines.extend(["", "## Flags", ""])
    report_lines.extend(all_flags if all_flags else ["- (none)"])
    report_path.write_text("\n".join(report_lines) + "\n", encoding="utf-8")

    print(f"deslop: {len(stats)} file(s), +{total_add} / -{total_rem} (net {net:+d})")
    print(f"flags: {len(all_flags)} finding(s)")
    print(f"report: {report_path.as_posix()}")
    return 0


def cmd_scope(args: argparse.Namespace) -> int:
    task_dir = Path(args.task_dir)
    state = load_state(task_dir)
    cur_round = state["round"]
    epoch = current_resume_epoch(state)
    snapshots = state.get("snapshots", {})
    cur_key = snapshot_key(epoch, cur_round)

    if cur_key not in snapshots:
        die(
            f"no snapshot recorded for round {cur_round}; wait for an accepted READY handoff "
            "to the verifier first."
        )

    logs_dir = task_dir / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    diff_path = logs_dir / f"scope-r{cur_round}.diff"

    cur_tree = snapshots[cur_key]
    repo_root = git_repo_root()
    if cur_tree is None or repo_root is None:
        diff_path.write_text("", encoding="utf-8")
        print(f"trio: notice: incremental review check is off (no git snapshot for round {cur_round}).")
        print(f"scope: {diff_path.as_posix()}")
        print("changed files: (unavailable)")
        return 0

    if cur_round == 1:
        # The tree at `init`, not today's HEAD: implementers often commit before READY, which would leave an empty diff.
        base_tree = state.get("base_tree") or git_head_tree(repo_root)
        scope_label = "whole change in scope"
    else:
        prev_tree = snapshots.get(snapshot_key(epoch, cur_round - 1))
        if prev_tree is None:
            diff_path.write_text("", encoding="utf-8")
            print(
                f"trio: notice: incremental review check is off "
                f"(no git snapshot for round {cur_round - 1})."
            )
            print(f"scope: {diff_path.as_posix()}")
            print("changed files: (unavailable)")
            return 0
        base_tree = prev_tree
        scope_label = f"incremental diff from round {cur_round - 1}"

    diff_proc = subprocess.run(
        ["git", "-c", "core.quotePath=false", "diff", "--no-renames", base_tree, cur_tree],
        cwd=str(repo_root),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    if diff_proc.returncode != 0:
        diff_path.write_text("", encoding="utf-8")
        print(
            f"trio: notice: incremental review check is off "
            f"(git diff failed: {diff_proc.stderr.strip()})."
        )
        print(f"scope: {diff_path.as_posix()}")
        print("changed files: (unavailable)")
        return 0

    names_proc = subprocess.run(
        ["git", "-c", "core.quotePath=false", "diff", "--no-renames", "--name-only", base_tree, cur_tree],
        cwd=str(repo_root),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    changed = [normalize_touched_path(l) for l in names_proc.stdout.splitlines() if l.strip()] if names_proc.returncode == 0 else []

    diff_path.write_text(diff_proc.stdout, encoding="utf-8")
    print(f"scope: round {cur_round} ({scope_label}) -> {diff_path.as_posix()}")
    if changed:
        print(f"changed files ({len(changed)}):")
        for fpath in changed:
            print(f"  - {fpath}")
    else:
        print("changed files (0): (none)")
    return 0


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

    p_accept = sub.add_parser("accept", help="Run locked accept.sh and record the deterministic verdict.")
    p_accept.add_argument("task_dir")
    p_accept.set_defaults(func=cmd_accept)

    p_relock = sub.add_parser("relock", help="Human-only: update locked accept.sh sha256 with a note.")
    p_relock.add_argument("task_dir")
    p_relock.add_argument("--note", required=True)
    p_relock.set_defaults(func=cmd_relock)

    p_baseline = sub.add_parser("baseline", help="Human-only: reset the git diff baseline for the current repo.")
    p_baseline.add_argument("task_dir")
    p_baseline.add_argument("--note", required=True)
    p_baseline.set_defaults(func=cmd_baseline)

    p_deslop = sub.add_parser("deslop", help="Generate a diff hygiene report for the current round.")
    p_deslop.add_argument("task_dir")
    p_deslop.add_argument("--base", default="HEAD")
    p_deslop.set_defaults(func=cmd_deslop)

    p_scope = sub.add_parser("scope", help="Write the review diff for the current round and list changed files.")
    p_scope.add_argument("task_dir")
    p_scope.set_defaults(func=cmd_scope)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
