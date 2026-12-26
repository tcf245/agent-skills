#!/usr/bin/env python3
"""Unit tests for skills/coding/crew-trio/scripts/trio.py."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TRIO = Path(__file__).resolve().parent / "trio.py"
sys.path.insert(0, str(TRIO.parent))

import trio  # noqa: E402


def run_trio(*args: str, input_text: str | None = None, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(TRIO), *args],
        input=input_text,
        cwd=str(cwd) if cwd else None,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


class TestTrio(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.task = self.root / "task"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def init_default(self, *extra: str) -> None:
        res = run_trio("init", str(self.task), "--goal", "Build and verify CI workflow", *extra, cwd=self.root)
        self.assertEqual(res.returncode, 0, msg=res.stderr)

    def read_state(self) -> dict:
        return json.loads((self.task / "state.json").read_text(encoding="utf-8"))

    def make_artifact(self, rel: str = "reports/check.md", content: str = "ok\n") -> Path:
        p = self.task / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        return p

    def make_findings(
        self,
        round_num: int,
        findings: list[dict] | None = None,
        deferred: list[dict] | None = None,
        task_dir: Path | None = None,
    ) -> str:
        tdir = task_dir or self.task
        rel = f"reports/findings-r{round_num}.json"
        payload: dict = {
            "findings": findings
            if findings is not None
            else [
                {
                    "id": "F1",
                    "class": "accept-failure",
                    "status": "open",
                    "summary": f"accept.sh failed in round {round_num}",
                    "instances": [{"file": "app.py", "line": 1}],
                    "evidence": f"logs/accept-r{round_num}.log",
                }
            ]
        }
        if deferred is not None:
            payload["deferred"] = deferred
        p = tdir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        return rel

    def init_git_repo(self, name: str = "repo", initial_files: dict[str, str] | None = None) -> Path:
        repo = self.root / name
        repo.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "init"], cwd=str(repo), check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=str(repo), check=True)
        subprocess.run(["git", "config", "user.name", "Tester"], cwd=str(repo), check=True)
        files = initial_files if initial_files is not None else {"app.py": "line1\nline2\nline3\n"}
        for rel, content in files.items():
            fp = repo / rel
            fp.parent.mkdir(parents=True, exist_ok=True)
            fp.write_text(content, encoding="utf-8")
        if files:
            subprocess.run(["git", "add", "-A"], cwd=str(repo), check=True)
            subprocess.run(["git", "commit", "-m", "init"], cwd=str(repo), check=True, stdout=subprocess.PIPE)
        return repo

    def send_impl_ready(
        self,
        round_num: int,
        max_rounds: int = 3,
        cwd: Path | None = None,
        task_dir: Path | None = None,
        touched: str | list[str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        tdir = task_dir or self.task
        (tdir / "logs").mkdir(parents=True, exist_ok=True)
        (tdir / "logs" / "work.log").write_text("ok\n", encoding="utf-8")
        (tdir / "logs" / f"deslop-r{round_num}.md").write_text("# clean\n", encoding="utf-8")
        touched_val = ", ".join(touched) if isinstance(touched, list) else touched
        touched_line = f"Touched: {touched_val}\n" if touched_val else ""
        note = (
            f"[impl -> verify] Status: READY (Round {round_num}/{max_rounds})\n"
            "Principle: Minimal Diff - scoped round change\n"
            f"Conclusion: Round {round_num} implementation ready\n"
            "Pointers: logs/work.log\n"
            f"Deslop: logs/deslop-r{round_num}.md\n"
            f"{touched_line}"
            "Next: Verify changes\n"
        )
        return run_trio("handoff", str(tdir), "-", input_text=note, cwd=cwd or self.root)

    def send_verify_fail(
        self,
        round_num: int,
        findings_rel: str,
        max_rounds: int = 3,
        cwd: Path | None = None,
        task_dir: Path | None = None,
    ) -> subprocess.CompletedProcess[str]:
        tdir = task_dir or self.task
        (tdir / "reports").mkdir(parents=True, exist_ok=True)
        (tdir / "reports" / "fail.md").write_text("fail\n", encoding="utf-8")
        acc = run_trio("accept", str(tdir), cwd=cwd or self.root)
        self.assertEqual(acc.returncode, 1, msg=acc.stderr)
        note = (
            f"[verify -> impl] Status: FAIL (Round {round_num}/{max_rounds})\n"
            "Principle: Prove It Works - accept.sh failed\n"
            f"Conclusion: Failure in round {round_num}\n"
            "Pointers: reports/fail.md\n"
            f"Findings: {findings_rel}\n"
            "Next: Fix findings\n"
        )
        return run_trio("handoff", str(tdir), "-", input_text=note, cwd=cwd or self.root)

    def test_init_defaults_and_own(self) -> None:
        self.init_default("--own", "impl=src/**", "--own", "env=infra/*")
        for rel in ("goal.md", "state.json", "accept.sh", "roles/env.md", "roles/impl.md", "roles/verify.md"):
            self.assertTrue((self.task / rel).is_file(), f"missing {rel}")
        for d in ("handoffs", "logs", "reports"):
            self.assertTrue((self.task / d).is_dir(), f"missing {d}")

        accept_sh = self.task / "accept.sh"
        self.assertTrue(os.access(accept_sh, os.X_OK))
        self.assertIn("accept.sh not written yet", accept_sh.read_text(encoding="utf-8"))

        state = self.read_state()
        self.assertEqual(state["roles"], ["env", "impl", "verify"])
        self.assertEqual(state["own"]["impl"], ["src/**"])
        self.assertEqual(state["own"]["env"], ["infra/*"])
        self.assertEqual(state["own"]["verify"], ["accept.sh", "reports/**"])
        self.assertEqual(state["round"], 1)
        self.assertEqual(state["max_rounds"], 3)
        self.assertEqual(state["status"], "OPEN")
        self.assertIsNone(state["accept_sha"])
        self.assertEqual(state["accept_runs"], [])

        impl_card = (self.task / "roles/impl.md").read_text(encoding="utf-8")
        self.assertIn("Cite one principle by name in every handoff; see SKILL.md Principles.", impl_card)
        for heading in ("## Own", "## Forbid", "## Artifact", "## Escalate"):
            self.assertIn(heading, impl_card)
        self.assertIn("src/**", impl_card)

        # Duplicate init refused
        dup = run_trio("init", str(self.task), "--goal", "Again", cwd=self.root)
        self.assertEqual(dup.returncode, 2)

    def test_init_role_validation(self) -> None:
        five = run_trio("init", str(self.root / "t5"), "--goal", "Too big", "--roles", "a,b,c,d,e", cwd=self.root)
        self.assertEqual(five.returncode, 2)
        self.assertIn("split the task; crews stay ~3 roles", five.stderr)

        reserved = run_trio("init", str(self.root / "th"), "--goal", "Bad", "--roles", "human,verify", cwd=self.root)
        self.assertEqual(reserved.returncode, 2)
        self.assertIn("reserved", reserved.stderr)

    def test_valid_ready_handoff_and_numbering(self) -> None:
        self.init_default()
        self.make_artifact("logs/setup.log")
        note = (
            "[env -> impl] Status: READY (Round 1/3)\n"
            "Principle: Pointers Not Logs - keep runner build output in logs/setup.log\n"
            "Conclusion: Local CI runner image is ready\n"
            "Pointers: logs/setup.log, abcdef1, https://example.com/run/1, run42\n"
            "Evidence:\n"
            "- runner image built\n"
            "Next: Implement workflow YAML\n"
        )
        res = run_trio("handoff", str(self.task), "-", input_text=note, cwd=self.root)
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        self.assertIn("001-env-impl-READY.md", res.stdout)
        self.assertIn("-> deliver this path to impl", res.stdout)
        saved = (self.task / "handoffs/001-env-impl-READY.md").read_text(encoding="utf-8")
        self.assertEqual(saved, note)

    def test_reject_over_15_lines(self) -> None:
        self.init_default()
        self.make_artifact("logs/a.log")
        lines = [
            "[env -> impl] Status: READY (Round 1/3)",
            "Principle: Pointers Not Logs - reference log file",
            "Conclusion: Ok",
            "Pointers: logs/a.log",
            "Evidence:",
        ] + [f"- item {i}" for i in range(11)] + ["Next: Go"]
        res = run_trio("handoff", str(self.task), "-", input_text="\n".join(lines), cwd=self.root)
        self.assertEqual(res.returncode, 2)
        self.assertIn("non-empty lines", res.stderr)

    def test_reject_over_5_evidence_lines(self) -> None:
        self.init_default()
        self.make_artifact("logs/a.log")
        note = (
            "[env -> impl] Status: READY (Round 1/3)\n"
            "Principle: Pointers Not Logs - reference log file\n"
            "Conclusion: Ok\n"
            "Pointers: logs/a.log\n"
            "Evidence:\n"
            "- 1\n- 2\n- 3\n- 4\n- 5\n- 6\n"
            "Next: Go\n"
        )
        res = run_trio("handoff", str(self.task), "-", input_text=note, cwd=self.root)
        self.assertEqual(res.returncode, 2)
        self.assertIn("Evidence", res.stderr)

    def test_reject_over_200_char_line(self) -> None:
        self.init_default()
        self.make_artifact("logs/a.log")
        long_text = "x" * 201
        note = (
            "[env -> impl] Status: READY (Round 1/3)\n"
            "Principle: Pointers Not Logs - reference log file\n"
            f"Conclusion: {long_text}\n"
            "Pointers: logs/a.log\n"
            "Next: Go\n"
        )
        res = run_trio("handoff", str(self.task), "-", input_text=note, cwd=self.root)
        self.assertEqual(res.returncode, 2)
        self.assertIn("logs/", res.stderr)

    def test_pointer_validation(self) -> None:
        self.init_default()
        missing = (
            "[env -> impl] Status: READY (Round 1/3)\n"
            "Principle: Pointers Not Logs - reference existing artifacts\n"
            "Conclusion: Ok\n"
            "Pointers: reports/missing.md\n"
            "Next: Go\n"
        )
        res = run_trio("handoff", str(self.task), "-", input_text=missing, cwd=self.root)
        self.assertEqual(res.returncode, 2)
        self.assertIn("write the artifact to disk first", res.stderr.lower())

        cwd_file = self.root / "note.txt"
        cwd_file.write_text("hi\n", encoding="utf-8")
        ok = (
            "[env -> impl] Status: READY (Round 1/3)\n"
            "Principle: Pointers Not Logs - pass valid pointers\n"
            "Conclusion: Ok\n"
            "Pointers: note.txt, 1234567abcdef, https://example.com/ci, 991122\n"
            "Next: Go\n"
        )
        res2 = run_trio("handoff", str(self.task), "-", input_text=ok, cwd=self.root)
        self.assertEqual(res2.returncode, 0, msg=res2.stderr)

    def test_wrong_round_header_shows_expected(self) -> None:
        self.init_default()
        self.make_artifact("logs/a.log")
        bad = (
            "[env -> impl] Status: READY (Round 2/3)\n"
            "Principle: Pointers Not Logs - reference log\n"
            "Conclusion: Ok\n"
            "Pointers: logs/a.log\n"
            "Next: Go\n"
        )
        res = run_trio("handoff", str(self.task), "-", input_text=bad, cwd=self.root)
        self.assertEqual(res.returncode, 2)
        self.assertIn("[env -> impl] Status: READY (Round 1/3)", res.stderr)

    def test_chinese_label_aliases_accepted(self) -> None:
        self.init_default()
        self.make_artifact("logs/a.log")
        self.make_artifact("logs/deslop-r1.md", "# clean\n")
        zh = (
            "[impl -> verify] 状态：READY（Round 1/3）\n"
            "原则：Prove It Works - 用日志验证环境与改动\n"
            "结论：环境已就绪\n"
            "产物/指针：logs/a.log，abcdef12\n"
            "去水：logs/deslop-r1.md\n"
            "关键证据：\n"
            "- 已验证依赖\n"
            "改动：logs/a.log\n"
            "下一步请求：开始验证\n"
        )
        res = run_trio("handoff", str(self.task), "-", input_text=zh, cwd=self.root)
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        self.assertIn("001-impl-verify-READY.md", res.stdout)

    def test_three_fails_block_then_resume(self) -> None:
        self.init_default()
        self.make_artifact("reports/fail.md")
        for r in (1, 2):
            acc = run_trio("accept", str(self.task), cwd=self.root)
            self.assertEqual(acc.returncode, 1)
            frel = self.make_findings(r)
            note = (
                f"[verify -> impl] Status: FAIL (Round {r}/3)\n"
                "Principle: Prove It Works - accept.sh exited non-zero\n"
                f"Conclusion: Failure {r}\n"
                "Pointers: reports/fail.md\n"
                f"Findings: {frel}\n"
                "Next: Fix issue\n"
            )
            res = run_trio("handoff", str(self.task), "-", input_text=note, cwd=self.root)
            self.assertEqual(res.returncode, 0, msg=res.stderr)
            if r == 2:
                self.assertIn("Attack the Premise", res.stdout)

        acc3 = run_trio("accept", str(self.task), cwd=self.root)
        self.assertEqual(acc3.returncode, 1)
        frel3 = self.make_findings(3)
        note3 = (
            "[verify -> impl] Status: FAIL (Round 3/3)\n"
            "Principle: Prove It Works - accept.sh still failing\n"
            "Conclusion: Failure 3\n"
            "Pointers: reports/fail.md\n"
            f"Findings: {frel3}\n"
            "Next: Fix issue\n"
        )
        res3 = run_trio("handoff", str(self.task), "-", input_text=note3, cwd=self.root)
        self.assertEqual(res3.returncode, 3, msg=res3.stderr)
        self.assertIn("STOP:", res3.stdout)
        self.assertIn("no convergence after 3 rounds", res3.stdout)

        blocked_try = run_trio("handoff", str(self.task), "-", input_text=note3, cwd=self.root)
        self.assertEqual(blocked_try.returncode, 2)
        self.assertIn("resume", blocked_try.stderr)

        res_resume = run_trio("resume", str(self.task), "--note", "Try simpler trigger", cwd=self.root)
        self.assertEqual(res_resume.returncode, 0, msg=res_resume.stderr)
        state = self.read_state()
        self.assertEqual(state["status"], "OPEN")
        self.assertEqual(state["round"], 1)
        self.assertTrue(any(h.get("type") == "resume" for h in state["history"]))

    def test_own_globs_enforced(self) -> None:
        self.init_default("--own", "env=infra/**", "--own", "impl=src/**")
        self.make_artifact("logs/a.log")
        bad = (
            "[impl -> verify] Status: READY (Round 1/3)\n"
            "Principle: Minimal Diff - test ownership boundary\n"
            "Conclusion: Changed infra\n"
            "Pointers: logs/a.log\n"
            "Touched: infra/setup.sh\n"
            "Next: Verify\n"
        )
        res = run_trio("handoff", str(self.task), "-", input_text=bad, cwd=self.root)
        self.assertEqual(res.returncode, 2)
        self.assertIn("not yours", res.stderr)
        self.assertIn("env", res.stderr)

    def test_ping_pong_triggers_blocked_and_resume_clears(self) -> None:
        self.init_default()
        self.make_artifact("logs/a.log")
        seq = [
            ("env", "impl"),
            ("impl", "env"),
            ("env", "impl"),
        ]
        for idx, (src, dst) in enumerate(seq, start=1):
            note = (
                f"[{src} -> {dst}] Status: READY (Round 1/3)\n"
                "Principle: Minimal Diff - targeted edit\n"
                f"Conclusion: Edit {idx}\n"
                "Pointers: logs/a.log\n"
                "Touched: .github/workflows/ci.yml\n"
                "Next: Review\n"
            )
            res = run_trio("handoff", str(self.task), "-", input_text=note, cwd=self.root)
            expected_rc = 3 if idx == 3 else 0
            self.assertEqual(res.returncode, expected_rc, msg=res.stderr + res.stdout)
            if idx == 3:
                self.assertIn("ping-pong on .github/workflows/ci.yml between env and impl", res.stdout)

        res_resume = run_trio("resume", str(self.task), "--note", "Assign ci.yml to impl", cwd=self.root)
        self.assertEqual(res_resume.returncode, 0, msg=res_resume.stderr)
        self.assertNotIn(".github/workflows/ci.yml", self.read_state()["touches"])

    def test_ready_to_human_verifier_only(self) -> None:
        self.init_default()
        self.make_artifact("reports/final.md")
        (self.task / "accept.sh").write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
        (self.task / "accept.sh").chmod(0o755)
        self.assertEqual(run_trio("accept", str(self.task), cwd=self.root).returncode, 0)

        from_impl = (
            "[impl -> human] Status: READY (Round 1/3)\n"
            "Principle: Prove It Works - attempted self approval\n"
            "Conclusion: Self approved\n"
            "Pointers: reports/final.md\n"
            "Next: Close\n"
        )
        res_bad = run_trio("handoff", str(self.task), "-", input_text=from_impl, cwd=self.root)
        self.assertEqual(res_bad.returncode, 2)
        self.assertIn("only the verifier can close the goal", res_bad.stderr)

        from_verify = (
            "[verify -> human] Status: READY (Round 1/3)\n"
            "Principle: Prove It Works - accept.sh passed\n"
            "Conclusion: All checks passed\n"
            "Pointers: reports/final.md\n"
            "Next: Done\n"
        )
        res_ok = run_trio("handoff", str(self.task), "-", input_text=from_verify, cwd=self.root)
        self.assertEqual(res_ok.returncode, 0, msg=res_ok.stderr)
        self.assertEqual(self.read_state()["status"], "DONE")

        t2 = self.root / "task2"
        run_trio("init", str(t2), "--goal", "Custom verifier", "--roles", "build,audit", "--verifier", "audit", cwd=self.root)
        (t2 / "reports").mkdir(exist_ok=True)
        (t2 / "reports/a.md").write_text("ok\n", encoding="utf-8")
        (t2 / "accept.sh").write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
        (t2 / "accept.sh").chmod(0o755)
        self.assertEqual(run_trio("accept", str(t2), cwd=self.root).returncode, 0)

        bad_blk = (
            "[build -> audit] Status: BLOCKED (Round 1/3)\n"
            "Conclusion: Need secret\n"
            "Pointers: reports/a.md\n"
            "Next: Unblock\n"
        )
        res_blk = run_trio("handoff", str(t2), "-", input_text=bad_blk, cwd=self.root)
        self.assertEqual(res_blk.returncode, 2)

        ok_audit = (
            "[audit -> human] Status: READY (Round 1/3)\n"
            "Principle: Prove It Works - accept.sh passed\n"
            "Conclusion: Passed\n"
            "Pointers: reports/a.md\n"
            "Next: Done\n"
        )
        res_audit = run_trio("handoff", str(t2), "-", input_text=ok_audit, cwd=self.root)
        self.assertEqual(res_audit.returncode, 0, msg=res_audit.stderr)
        self.assertEqual(json.loads((t2 / "state.json").read_text(encoding="utf-8"))["status"], "DONE")

    def test_status_and_run(self) -> None:
        self.init_default()
        self.make_artifact("logs/a.log")
        for i in range(4):
            note = (
                "[env -> impl] Status: READY (Round 1/3)\n"
                "Principle: Pointers Not Logs - keep output in logs\n"
                f"Conclusion: Step {i}\n"
                "Pointers: logs/a.log\n"
                "Next: Next\n"
            )
            self.assertEqual(run_trio("handoff", str(self.task), "-", input_text=note, cwd=self.root).returncode, 0)

        st = run_trio("status", str(self.task), cwd=self.root)
        self.assertEqual(st.returncode, 0, msg=st.stderr)
        st_lines = st.stdout.strip().splitlines()
        self.assertLessEqual(len(st_lines), 10)
        self.assertIn("Build and verify CI workflow", st.stdout)
        self.assertIn("Round 1/3", st.stdout)
        self.assertIn("004-env-impl-READY.md", st.stdout)
        self.assertNotIn("001-env-impl-READY.md", st.stdout)

        r_ok = run_trio(
            "run", str(self.task), "tailtest", "--",
            sys.executable, "-c", "print('\\n'.join(f'line{i}' for i in range(1, 9)))",
            cwd=self.root,
        )
        self.assertEqual(r_ok.returncode, 0, msg=r_ok.stderr)
        out_lines = r_ok.stdout.strip().splitlines()
        self.assertEqual(len(out_lines), 6)
        self.assertIn("line4", r_ok.stdout)
        self.assertNotIn("line3", r_ok.stdout)
        full_log = (self.task / "logs/tailtest.log").read_text(encoding="utf-8")
        self.assertIn("line1", full_log)
        self.assertIn("line8", full_log)

        r_fail = run_trio("run", str(self.task), "failtest", "--", sys.executable, "-c", "import sys; sys.exit(7)", cwd=self.root)
        self.assertEqual(r_fail.returncode, 7)

    def test_principle_validation(self) -> None:
        self.init_default()
        self.make_artifact("logs/a.log")
        bad = (
            "[env -> impl] Status: READY (Round 1/3)\n"
            "Principle: Move Fast - ship it\n"
            "Conclusion: Ok\n"
            "Pointers: logs/a.log\n"
            "Next: Go\n"
        )
        res = run_trio("handoff", str(self.task), "-", input_text=bad, cwd=self.root)
        self.assertEqual(res.returncode, 2)
        self.assertIn("Prove It Works", res.stderr)
        self.assertIn("Attack the Premise", res.stderr)

        good = (
            "[env -> impl] Status: READY (Round 1/3)\n"
            "Principle: minimal diff - only changed needed config\n"
            "Conclusion: Ok\n"
            "Pointers: logs/a.log\n"
            "Next: Go\n"
        )
        res_ok = run_trio("handoff", str(self.task), "-", input_text=good, cwd=self.root)
        self.assertEqual(res_ok.returncode, 0, msg=res_ok.stderr)

        blk = (
            "[impl -> human] Status: BLOCKED (Round 1/3)\n"
            "Conclusion: Need secret token\n"
            "Pointers: logs/a.log\n"
            "Next: Provide token\n"
        )
        res_blk = run_trio("handoff", str(self.task), "-", input_text=blk, cwd=self.root)
        self.assertEqual(res_blk.returncode, 3, msg=res_blk.stderr)

    def test_deslop_gate_on_impl_to_verify(self) -> None:
        self.init_default()
        self.make_artifact("logs/a.log")
        missing = (
            "[impl -> verify] Status: READY (Round 1/3)\n"
            "Principle: Minimal Diff - small change\n"
            "Conclusion: Done\n"
            "Pointers: logs/a.log\n"
            "Next: Check\n"
        )
        r1 = run_trio("handoff", str(self.task), "-", input_text=missing, cwd=self.root)
        self.assertEqual(r1.returncode, 2)
        self.assertIn("trio.py deslop", r1.stderr)

        self.make_artifact("logs/deslop-r2.md", "# wrong round\n")
        wrong_round = missing + "Deslop: logs/deslop-r2.md\n"
        r2 = run_trio("handoff", str(self.task), "-", input_text=wrong_round, cwd=self.root)
        self.assertEqual(r2.returncode, 2)
        self.assertIn("deslop-r1", r2.stderr)

        self.make_artifact("logs/deslop-r1.md", "# clean\n")
        ok = missing + "Deslop: logs/deslop-r1.md\n"
        r3 = run_trio("handoff", str(self.task), "-", input_text=ok, cwd=self.root)
        self.assertEqual(r3.returncode, 0, msg=r3.stderr)

    def test_deslop_command_flags_and_net_delta(self) -> None:
        self.init_default()
        outside = run_trio("deslop", str(self.task), cwd=self.root)
        self.assertEqual(outside.returncode, 2)

        repo = self.root / "repo"
        repo.mkdir()
        subprocess.run(["git", "init"], cwd=str(repo), check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=str(repo), check=True)
        subprocess.run(["git", "config", "user.name", "Tester"], cwd=str(repo), check=True)
        src = repo / "app.py"
        src.write_text("a = 1\nb = 2\n", encoding="utf-8")
        subprocess.run(["git", "add", "app.py"], cwd=str(repo), check=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=str(repo), check=True, stdout=subprocess.PIPE)

        src.write_text("a = 1\ntry:\n    run()\nexcept:  # TODO fix\n    pass\n", encoding="utf-8")
        res = run_trio("deslop", str(self.task), cwd=repo)
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        self.assertIn("+4 / -1 (net +3)", res.stdout)
        report_path = self.task / "logs/deslop-r1.md"
        self.assertTrue(report_path.is_file())
        report = report_path.read_text(encoding="utf-8")
        self.assertIn("TODO/FIXME/XXX", report)
        self.assertIn("bare except", report)

    def test_accept_locks_sha_and_relock(self) -> None:
        self.init_default()
        script = self.task / "accept.sh"
        script.write_text("#!/usr/bin/env bash\necho ok1\necho ok2\nexit 0\n", encoding="utf-8")
        script.chmod(0o755)
        r1 = run_trio("accept", str(self.task), cwd=self.root)
        self.assertEqual(r1.returncode, 0, msg=r1.stderr)
        self.assertIn("PASS", r1.stdout)
        self.assertIn("logs/accept-r1.log", r1.stdout)
        self.assertTrue((self.task / "logs/accept-r1.log").is_file())
        sha1 = self.read_state()["accept_sha"]
        self.assertTrue(sha1)

        script.write_text("#!/usr/bin/env bash\necho drifted\nexit 0\n", encoding="utf-8")
        r_drift = run_trio("accept", str(self.task), cwd=self.root)
        self.assertEqual(r_drift.returncode, 2)
        self.assertIn("relock", r_drift.stderr)

        r_relock = run_trio("relock", str(self.task), "--note", "Updated criterion", cwd=self.root)
        self.assertEqual(r_relock.returncode, 0, msg=r_relock.stderr)
        state = self.read_state()
        self.assertNotEqual(state["accept_sha"], sha1)
        self.assertTrue(any(h.get("type") == "relock" and h.get("note") == "Updated criterion" for h in state["history"]))

        r2 = run_trio("accept", str(self.task), cwd=self.root)
        self.assertEqual(r2.returncode, 0, msg=r2.stderr)

    def test_verifier_requires_accept_run(self) -> None:
        self.init_default()
        self.make_artifact("reports/v.md")

        ready = (
            "[verify -> human] Status: READY (Round 1/3)\n"
            "Principle: Prove It Works - accept passed\n"
            "Conclusion: Passed\n"
            "Pointers: reports/v.md\n"
            "Next: Done\n"
        )
        r_no_acc = run_trio("handoff", str(self.task), "-", input_text=ready, cwd=self.root)
        self.assertEqual(r_no_acc.returncode, 2)
        self.assertIn("trio.py accept", r_no_acc.stderr)

        frel = self.make_findings(1)
        fail = (
            "[verify -> impl] Status: FAIL (Round 1/3)\n"
            "Principle: Prove It Works - accept failed\n"
            "Conclusion: Failed\n"
            "Pointers: reports/v.md\n"
            f"Findings: {frel}\n"
            "Next: Fix\n"
        )
        r_fail_no_acc = run_trio("handoff", str(self.task), "-", input_text=fail, cwd=self.root)
        self.assertEqual(r_fail_no_acc.returncode, 2)
        self.assertIn("trio.py accept", r_fail_no_acc.stderr)

        self.assertEqual(run_trio("accept", str(self.task), cwd=self.root).returncode, 1)
        self.assertEqual(run_trio("handoff", str(self.task), "-", input_text=ready, cwd=self.root).returncode, 2)
        self.assertEqual(run_trio("handoff", str(self.task), "-", input_text=fail, cwd=self.root).returncode, 0)

    def test_attack_the_premise_after_two_fails(self) -> None:
        self.init_default()
        self.make_artifact("reports/fail.md")
        for r in (1, 2):
            self.assertEqual(run_trio("accept", str(self.task), cwd=self.root).returncode, 1)
            frel = self.make_findings(r)
            fail = (
                f"[verify -> impl] Status: FAIL (Round {r}/3)\n"
                "Principle: Prove It Works - accept.sh failed\n"
                f"Conclusion: Fail {r}\n"
                "Pointers: reports/fail.md\n"
                f"Findings: {frel}\n"
                "Next: Retry\n"
            )
            res = run_trio("handoff", str(self.task), "-", input_text=fail, cwd=self.root)
            self.assertEqual(res.returncode, 0, msg=res.stderr)
            if r == 2:
                self.assertIn("Attack the Premise", res.stdout)
                self.assertIn("reports/premises-r3.md", res.stdout)

        self.make_artifact("logs/deslop-r3.md", "# clean\n")
        no_prem = (
            "[impl -> verify] Status: READY (Round 3/3)\n"
            "Principle: Minimal Diff - patched again\n"
            "Conclusion: Retry\n"
            "Pointers: reports/fail.md\n"
            "Deslop: logs/deslop-r3.md\n"
            "Next: Check\n"
        )
        self.assertEqual(run_trio("handoff", str(self.task), "-", input_text=no_prem, cwd=self.root).returncode, 2)

        self.make_artifact("reports/premises-r3.md", "- Shared assumption A: refuted by log\n")
        with_prem = (
            "[impl -> verify] Status: READY (Round 3/3)\n"
            "Principle: Attack the Premise - assumption A was refuted\n"
            "Conclusion: New approach\n"
            "Pointers: reports/premises-r3.md\n"
            "Deslop: logs/deslop-r3.md\n"
            "Premises: reports/premises-r3.md\n"
            "Next: Verify new approach\n"
        )
        r_ok = run_trio("handoff", str(self.task), "-", input_text=with_prem, cwd=self.root)
        self.assertEqual(r_ok.returncode, 0, msg=r_ok.stderr)

    def test_snapshot_preserves_index_includes_uncommitted_untracked_and_excludes_task_dir(self) -> None:
        repo = self.init_git_repo(initial_files={"app.py": "a = 1\n", "staged.py": "s = 1\n"})
        inner_task = repo / ".trio-task"
        res_init = run_trio("init", str(inner_task), "--goal", "Convergent check", cwd=repo)
        self.assertEqual(res_init.returncode, 0, msg=res_init.stderr)

        # Stage staged.py in the real index, modify app.py unstaged, add untracked new.py
        (repo / "staged.py").write_text("s = 2\n", encoding="utf-8")
        subprocess.run(["git", "add", "staged.py"], cwd=str(repo), check=True)
        (repo / "app.py").write_text("a = 2\n", encoding="utf-8")
        (repo / "new.py").write_text("n = 1\n", encoding="utf-8")

        cached_before = subprocess.run(
            ["git", "diff", "--cached"], cwd=str(repo), check=True, stdout=subprocess.PIPE, text=True
        ).stdout
        status_before = subprocess.run(
            ["git", "status", "--porcelain"], cwd=str(repo), check=True, stdout=subprocess.PIPE, text=True
        ).stdout

        r_ready = self.send_impl_ready(
            1, cwd=repo, task_dir=inner_task, touched="app.py, staged.py, new.py"
        )
        self.assertEqual(r_ready.returncode, 0, msg=r_ready.stderr)

        state = json.loads((inner_task / "state.json").read_text(encoding="utf-8"))
        snap = state["snapshots"]["0:1"]
        self.assertIsInstance(snap, str)
        self.assertEqual(len(snap), 40)

        # Real index and worktree status must be completely untouched
        cached_after = subprocess.run(
            ["git", "diff", "--cached"], cwd=str(repo), check=True, stdout=subprocess.PIPE, text=True
        ).stdout
        status_after = subprocess.run(
            ["git", "status", "--porcelain"], cwd=str(repo), check=True, stdout=subprocess.PIPE, text=True
        ).stdout
        self.assertEqual(cached_after, cached_before)
        self.assertEqual(status_after, status_before)

        # Scope in round 1 includes uncommitted, staged, and untracked files, but excludes task_dir
        sc = run_trio("scope", str(inner_task), cwd=repo)
        self.assertEqual(sc.returncode, 0, msg=sc.stderr)
        self.assertIn("whole change in scope", sc.stdout)
        changed_section = sc.stdout.split("changed files", 1)[1]
        self.assertIn("app.py", changed_section)
        self.assertIn("staged.py", changed_section)
        self.assertIn("new.py", changed_section)
        self.assertNotIn(".trio-task", changed_section)
        diff_file = inner_task / "logs/scope-r1.diff"
        self.assertTrue(diff_file.is_file())
        diff_text = diff_file.read_text(encoding="utf-8")
        self.assertIn("new.py", diff_text)
        self.assertNotIn(".trio-task", diff_text)

    def test_scope_round2_incremental_and_resume_epoch_isolation(self) -> None:
        repo = self.init_git_repo(initial_files={"a.py": "a = 1\n", "b.py": "b = 1\n"})
        self.init_default("--max-rounds", "3")

        (repo / "a.py").write_text("a = 2\n", encoding="utf-8")
        self.assertEqual(self.send_impl_ready(1, cwd=repo).returncode, 0)
        sc1 = run_trio("scope", str(self.task), cwd=repo)
        self.assertEqual(sc1.returncode, 0, msg=sc1.stderr)
        self.assertIn("a.py", sc1.stdout)
        self.assertNotIn("b.py", sc1.stdout)

        f1 = self.make_findings(1, [{"id": "F1", "class": "bad-a", "status": "open", "summary": "a wrong", "instances": [{"file": "a.py", "line": 1}], "evidence": "logs/accept-r1.log"}])
        self.assertEqual(self.send_verify_fail(1, f1, cwd=repo).returncode, 0)

        # Round 2 touches only b.py
        (repo / "b.py").write_text("b = 2\n", encoding="utf-8")
        self.assertEqual(self.send_impl_ready(2, cwd=repo, touched="b.py").returncode, 0)
        sc2 = run_trio("scope", str(self.task), cwd=repo)
        self.assertEqual(sc2.returncode, 0, msg=sc2.stderr)
        self.assertIn("incremental diff from round 1", sc2.stdout)
        self.assertIn("b.py", sc2.stdout)
        self.assertNotIn("a.py", sc2.stdout)

        # Block and resume -> epoch 1, round 1 must not use epoch 0 snapshot as base
        blk = (
            "[impl -> human] Status: BLOCKED (Round 2/3)\n"
            "Conclusion: Need decision\n"
            "Pointers: logs/work.log\n"
            "Next: Decide\n"
        )
        self.assertEqual(run_trio("handoff", str(self.task), "-", input_text=blk, cwd=repo).returncode, 3)
        self.assertEqual(run_trio("resume", str(self.task), "--note", "New epoch", cwd=repo).returncode, 0)

        self.assertEqual(self.send_impl_ready(1, cwd=repo).returncode, 0)
        state = self.read_state()
        self.assertIn("0:1", state["snapshots"])
        self.assertIn("1:1", state["snapshots"])

        sc_new = run_trio("scope", str(self.task), cwd=repo)
        self.assertEqual(sc_new.returncode, 0, msg=sc_new.stderr)
        self.assertIn("whole change in scope", sc_new.stdout)
        # Whole change from HEAD includes both a.py and b.py (not diff against old epoch)
        self.assertIn("a.py", sc_new.stdout)
        self.assertIn("b.py", sc_new.stdout)

    def test_scope_round1_covers_work_committed_before_ready(self) -> None:
        repo = self.init_git_repo(initial_files={"a.py": "a = 1\n"})
        self.assertEqual(
            run_trio("init", str(self.task), "--goal", "G", "--roles", "impl,verify", cwd=repo).returncode, 0
        )
        (repo / "a.py").write_text("a = 2\n", encoding="utf-8")
        subprocess.run(["git", "commit", "-qam", "work"], cwd=repo, check=True)
        self.assertEqual(self.send_impl_ready(1, cwd=repo, touched="a.py").returncode, 0)
        sc = run_trio("scope", str(self.task), cwd=repo)
        self.assertEqual(sc.returncode, 0, msg=sc.stderr)
        self.assertIn("a.py", sc.stdout)

    def test_added_line_that_looks_like_a_file_header_keeps_its_file(self) -> None:
        repo = self.init_git_repo(initial_files={"a.txt": "one\n"})
        base = trio.git_head_tree(repo)
        (repo / "a.txt").write_text("one\n++ b/other.txt\n" + "x\n" * 3, encoding="utf-8")
        subprocess.run(["git", "commit", "-qam", "w"], cwd=repo, check=True)
        # `git diff -U0` prints the second line as `+++ b/other.txt`
        info, err = trio.compute_tree_diff(repo, base, trio.git_head_tree(repo))
        self.assertIsNone(err)
        self.assertEqual(info["hunks"], {"a.txt": [(2, 5)]})

    def test_findings_schema_validation_and_chinese_alias(self) -> None:
        self.init_default()
        self.make_artifact("reports/fail.md")
        self.assertEqual(run_trio("accept", str(self.task), cwd=self.root).returncode, 1)

        # Missing Findings field rejected
        no_findings = (
            "[verify -> impl] Status: FAIL (Round 1/3)\n"
            "Principle: Prove It Works - accept failed\n"
            "Conclusion: Failed\n"
            "Pointers: reports/fail.md\n"
            "Next: Fix\n"
        )
        r_miss = run_trio("handoff", str(self.task), "-", input_text=no_findings, cwd=self.root)
        self.assertEqual(r_miss.returncode, 2)
        self.assertIn("Findings", r_miss.stderr)

        # Reject bad cases: zero open, duplicate ids, non-kebab class, empty instances, line 0
        bad_payloads = [
            [{"id": "F1", "class": "bad-val", "status": "fixed", "summary": "x", "instances": [{"file": "a.py", "line": 1}], "evidence": "e"}],
            [
                {"id": "F1", "class": "bad-a", "status": "open", "summary": "x", "instances": [{"file": "a.py", "line": 1}], "evidence": "e"},
                {"id": "F1", "class": "bad-b", "status": "open", "summary": "y", "instances": [{"file": "b.py", "line": 1}], "evidence": "e"},
            ],
            [{"id": "F1", "class": "BadClass", "status": "open", "summary": "x", "instances": [{"file": "a.py", "line": 1}], "evidence": "e"}],
            [{"id": "F1", "class": "bad-val", "status": "open", "summary": "x", "instances": [], "evidence": "e"}],
            [{"id": "F1", "class": "bad-val", "status": "open", "summary": "x", "instances": [{"file": "a.py", "line": 0}], "evidence": "e"}],
        ]
        for payload in bad_payloads:
            frel = self.make_findings(1, payload)
            note = no_findings + f"Findings: {frel}\n"
            res = run_trio("handoff", str(self.task), "-", input_text=note, cwd=self.root)
            self.assertEqual(res.returncode, 2, msg=f"expected reject for {payload}")

        # Allow valid findings with Chinese label alias and deferred list
        frel_ok = self.make_findings(
            1,
            [{"id": "F1", "class": "missing-check", "status": "open", "summary": "Missing check", "instances": [{"file": "a.py", "line": 3}], "evidence": "logs/accept-r1.log"}],
            deferred=[{"file": "old.py", "summary": "pre-existing cleanup"}],
        )
        zh_fail = (
            "[verify -> impl] 状态：FAIL（Round 1/3）\n"
            "原则：Prove It Works - 验收失败\n"
            "结论：存在未通过项\n"
            "产物/指针：reports/fail.md\n"
            f"问题清单：{frel_ok}\n"
            "下一步请求：修复 F1\n"
        )
        r_zh = run_trio("handoff", str(self.task), "-", input_text=zh_fail, cwd=self.root)
        self.assertEqual(r_zh.returncode, 0, msg=r_zh.stderr)

    def test_findings_one_open_per_class(self) -> None:
        self.init_default()
        self.make_artifact("reports/fail.md")
        self.assertEqual(run_trio("accept", str(self.task), cwd=self.root).returncode, 1)

        dup_class = self.make_findings(
            1,
            [
                {"id": "F1", "class": "null-deref", "status": "open", "summary": "a", "instances": [{"file": "a.py", "line": 1}], "evidence": "e"},
                {"id": "F2", "class": "null-deref", "status": "open", "summary": "b", "instances": [{"file": "b.py", "line": 2}], "evidence": "e"},
            ],
        )
        res_bad = self.send_verify_fail(1, dup_class)
        self.assertEqual(res_bad.returncode, 2)
        self.assertIn("merge the instances into one finding", res_bad.stderr)

        merged = self.make_findings(
            1,
            [
                {
                    "id": "F1",
                    "class": "null-deref",
                    "status": "open",
                    "summary": "null deref in a and b",
                    "instances": [{"file": "a.py", "line": 1}, {"file": "b.py", "line": 2}],
                    "evidence": "e",
                },
                {"id": "F2", "class": "null-deref", "status": "wontfix", "summary": "archived", "instances": [{"file": "c.py", "line": 3}], "evidence": "e"},
            ],
        )
        res_ok = self.send_verify_fail(1, merged)
        self.assertEqual(res_ok.returncode, 0, msg=res_ok.stderr)

    def test_findings_round2_carry_forward(self) -> None:
        repo = self.init_git_repo(initial_files={"a.py": "a = 1\n", "b.py": "b = 1\n"})
        self.init_default()
        (repo / "a.py").write_text("a = 2\n", encoding="utf-8")
        self.assertEqual(self.send_impl_ready(1, cwd=repo).returncode, 0)

        f1 = self.make_findings(
            1,
            [
                {"id": "F1", "class": "err-a", "status": "open", "summary": "a", "instances": [{"file": "a.py", "line": 1}], "evidence": "e"},
                {"id": "F2", "class": "err-b", "status": "open", "summary": "b", "instances": [{"file": "b.py", "line": 1}], "evidence": "e"},
            ],
        )
        self.assertEqual(self.send_verify_fail(1, f1, cwd=repo).returncode, 0)

        (repo / "b.py").write_text("b = 2\n", encoding="utf-8")
        self.assertEqual(self.send_impl_ready(2, cwd=repo, touched="b.py").returncode, 0)

        # Dropping F2 silently is rejected
        f2_drop = self.make_findings(
            2,
            [{"id": "F1", "class": "err-a", "status": "open", "summary": "a", "instances": [{"file": "a.py", "line": 1}], "evidence": "e"}],
        )
        res_drop = self.send_verify_fail(2, f2_drop, cwd=repo)
        self.assertEqual(res_drop.returncode, 2)
        self.assertIn("F2", res_drop.stderr)

        # Carrying both F1 and F2 forward passes
        f2_ok = self.make_findings(
            2,
            [
                {"id": "F1", "class": "err-a", "status": "open", "summary": "a", "instances": [{"file": "a.py", "line": 1}], "evidence": "e"},
                {"id": "F2", "class": "err-b", "status": "fixed", "summary": "b fixed", "instances": [{"file": "b.py", "line": 1}], "evidence": "e"},
            ],
        )
        res_ok = self.send_verify_fail(2, f2_ok, cwd=repo)
        self.assertEqual(res_ok.returncode, 0, msg=res_ok.stderr)

    def test_findings_closed_reraise_rejected_unless_file_touched(self) -> None:
        repo = self.init_git_repo(initial_files={"a.py": "a = 1\n", "b.py": "b = 1\n"})
        self.init_default("--max-rounds", "5")

        # Round 1: touch a.py and b.py; mark F1 wontfix, F2 open
        (repo / "a.py").write_text("a = 2\n", encoding="utf-8")
        (repo / "b.py").write_text("b = 2\n", encoding="utf-8")
        self.assertEqual(self.send_impl_ready(1, max_rounds=5, cwd=repo).returncode, 0)
        f1 = self.make_findings(
            1,
            [
                {"id": "F1", "class": "style-a", "status": "wontfix", "summary": "a", "instances": [{"file": "a.py", "line": 1}], "evidence": "e"},
                {"id": "F2", "class": "bug-b", "status": "open", "summary": "b", "instances": [{"file": "b.py", "line": 1}], "evidence": "e"},
            ],
        )
        self.assertEqual(self.send_verify_fail(1, f1, max_rounds=5, cwd=repo).returncode, 0)

        # Round 2: touch only b.py -> reopening F1 or new id with same class on a.py must be rejected
        (repo / "b.py").write_text("b = 3\n", encoding="utf-8")
        self.assertEqual(self.send_impl_ready(2, max_rounds=5, cwd=repo, touched="b.py").returncode, 0)

        reopen_same_id = self.make_findings(
            2,
            [
                {"id": "F1", "class": "style-a", "status": "open", "summary": "reopen a", "instances": [{"file": "a.py", "line": 1}], "evidence": "e"},
                {"id": "F2", "class": "bug-b", "status": "open", "summary": "b", "instances": [{"file": "b.py", "line": 1}], "evidence": "e"},
            ],
        )
        r_reopen = self.send_verify_fail(2, reopen_same_id, max_rounds=5, cwd=repo)
        self.assertEqual(r_reopen.returncode, 2)
        self.assertIn("F1", r_reopen.stderr)

        reopen_new_id = self.make_findings(
            2,
            [
                {"id": "F1", "class": "style-a", "status": "wontfix", "summary": "a", "instances": [{"file": "a.py", "line": 1}], "evidence": "e"},
                {"id": "F2", "class": "bug-b", "status": "open", "summary": "b", "instances": [{"file": "b.py", "line": 1}], "evidence": "e"},
                {"id": "F3", "class": "style-a", "status": "open", "summary": "new id same class on a", "instances": [{"file": "a.py", "line": 1}, {"file": "b.py", "line": 1}], "evidence": "e"},
            ],
        )
        r_new_id = self.send_verify_fail(2, reopen_new_id, max_rounds=5, cwd=repo)
        self.assertEqual(r_new_id.returncode, 2)
        self.assertIn("re-raises closed", r_new_id.stderr)

        # Keep F1 wontfix and F2 open -> succeeds, advancing to round 3
        f2_ok = self.make_findings(
            2,
            [
                {"id": "F1", "class": "style-a", "status": "wontfix", "summary": "a", "instances": [{"file": "a.py", "line": 1}], "evidence": "e"},
                {"id": "F2", "class": "bug-b", "status": "open", "summary": "b", "instances": [{"file": "b.py", "line": 1}], "evidence": "e"},
            ],
        )
        self.assertEqual(self.send_verify_fail(2, f2_ok, max_rounds=5, cwd=repo).returncode, 0)

        # Round 3: touch a.py -> reopening F1 is now allowed!
        (repo / "a.py").write_text("a = 3\n", encoding="utf-8")
        self.make_artifact("reports/premises-r3.md", "- Assumed b.py fix was enough: refuted by accept log\n")
        self.make_artifact("logs/deslop-r3.md", "# clean\n")
        r3_note = (
            "[impl -> verify] Status: READY (Round 3/5)\n"
            "Principle: Attack the Premise - premise refuted by logs\n"
            "Conclusion: Touched a.py\n"
            "Pointers: reports/premises-r3.md\n"
            "Deslop: logs/deslop-r3.md\n"
            "Premises: reports/premises-r3.md\n"
            "Touched: a.py\n"
            "Next: Verify\n"
        )
        self.assertEqual(run_trio("handoff", str(self.task), "-", input_text=r3_note, cwd=repo).returncode, 0)

        f3_reopen_ok = self.make_findings(
            3,
            [
                {"id": "F1", "class": "style-a", "status": "open", "summary": "a regressed", "instances": [{"file": "a.py", "line": 1}], "evidence": "e"},
                {"id": "F2", "class": "bug-b", "status": "fixed", "summary": "b fixed", "instances": [{"file": "b.py", "line": 1}], "evidence": "e"},
            ],
        )
        r3_ok = self.send_verify_fail(3, f3_reopen_ok, max_rounds=5, cwd=repo)
        self.assertEqual(r3_ok.returncode, 0, msg=r3_ok.stderr)

    def test_findings_round2_new_finding_hunk_window_and_blocks_goal(self) -> None:
        initial_app = "\n".join(f"line_{i} = {i}" for i in range(1, 21)) + "\n"
        repo = self.init_git_repo(initial_files={"app.py": initial_app, "other.py": "x = 1\n"})
        self.init_default("--max-rounds", "4")
        (self.task / "goal.md").write_text(
            "# Goal\n\nShip feature safely.\n\n"
            "## Done when\n\n"
            "- [ ] All endpoints validate auth tokens   before returning data\n",
            encoding="utf-8",
        )

        # Round 1
        lines = initial_app.splitlines()
        lines[0] = "line_1 = 99"
        (repo / "app.py").write_text("\n".join(lines) + "\n", encoding="utf-8")
        self.assertEqual(self.send_impl_ready(1, max_rounds=4, cwd=repo).returncode, 0)
        f1 = self.make_findings(
            1,
            [{"id": "F1", "class": "init-err", "status": "open", "summary": "line 1", "instances": [{"file": "app.py", "line": 1}], "evidence": "e"}],
        )
        self.assertEqual(self.send_verify_fail(1, f1, max_rounds=4, cwd=repo).returncode, 0)

        # Round 2: modify ONLY line 10 of app.py
        lines[9] = "line_10 = 100"
        (repo / "app.py").write_text("\n".join(lines) + "\n", encoding="utf-8")
        self.assertEqual(self.send_impl_ready(2, max_rounds=4, cwd=repo, touched="app.py").returncode, 0)

        # New finding on unchanged file -> rejected with deferred hint
        f2_other = self.make_findings(
            2,
            [
                {"id": "F1", "class": "init-err", "status": "fixed", "summary": "fixed", "instances": [{"file": "app.py", "line": 1}], "evidence": "e"},
                {"id": "F2", "class": "old-issue", "status": "open", "summary": "other file", "instances": [{"file": "other.py", "line": 1}], "evidence": "e"},
            ],
        )
        r_other = self.send_verify_fail(2, f2_other, max_rounds=4, cwd=repo)
        self.assertEqual(r_other.returncode, 2)
        self.assertIn("deferred", r_other.stderr)

        # New finding on changed file but >3 lines away (line 14 vs hunk line 10) -> rejected
        f2_far = self.make_findings(
            2,
            [
                {"id": "F1", "class": "init-err", "status": "fixed", "summary": "fixed", "instances": [{"file": "app.py", "line": 1}], "evidence": "e"},
                {"id": "F2", "class": "far-line", "status": "open", "summary": "line 14", "instances": [{"file": "app.py", "line": 14}], "evidence": "e"},
            ],
        )
        r_far = self.send_verify_fail(2, f2_far, max_rounds=4, cwd=repo)
        self.assertEqual(r_far.returncode, 2)
        self.assertIn("deferred", r_far.stderr)

        # Bogus blocks_goal not in goal.md Done when -> rejected
        f2_bad_bg = self.make_findings(
            2,
            [
                {"id": "F1", "class": "init-err", "status": "fixed", "summary": "fixed", "instances": [{"file": "app.py", "line": 1}], "evidence": "e"},
                {"id": "F2", "class": "old-issue", "status": "open", "summary": "other", "instances": [{"file": "other.py", "line": 1}], "evidence": "e", "blocks_goal": "Not in done when"},
            ],
        )
        r_bad_bg = self.send_verify_fail(2, f2_bad_bg, max_rounds=4, cwd=repo)
        self.assertEqual(r_bad_bg.returncode, 2)
        self.assertIn("deferred", r_bad_bg.stderr)

        # Valid: F2 within 3 lines of hunk (line 13) AND F3 outside diff with verbatim whitespace-normalised blocks_goal
        f2_ok = self.make_findings(
            2,
            [
                {"id": "F1", "class": "init-err", "status": "fixed", "summary": "fixed", "instances": [{"file": "app.py", "line": 1}], "evidence": "e"},
                {"id": "F2", "class": "near-line", "status": "open", "summary": "within 3 lines", "instances": [{"file": "app.py", "line": 13}], "evidence": "e"},
                {
                    "id": "F3",
                    "class": "auth-gap",
                    "status": "open",
                    "summary": "missing token check",
                    "instances": [{"file": "other.py", "line": 1}],
                    "evidence": "e",
                    "blocks_goal": "All endpoints validate auth tokens before returning data",
                },
            ],
        )
        r_ok = self.send_verify_fail(2, f2_ok, max_rounds=4, cwd=repo)
        self.assertEqual(r_ok.returncode, 0, msg=r_ok.stderr)

    def test_findings_deleted_and_renamed_files(self) -> None:
        repo = self.init_git_repo(initial_files={"old.py": "x = 1\ny = 2\n", "drop.py": "d = 1\n"})
        self.init_default()
        (repo / "old.py").write_text("x = 2\ny = 2\n", encoding="utf-8")
        self.assertEqual(self.send_impl_ready(1, cwd=repo).returncode, 0)
        f1 = self.make_findings(
            1,
            [{"id": "F1", "class": "init-err", "status": "open", "summary": "x", "instances": [{"file": "old.py", "line": 1}], "evidence": "e"}],
        )
        self.assertEqual(self.send_verify_fail(1, f1, cwd=repo).returncode, 0)

        # Round 2: rename old.py -> new.py and delete drop.py
        (repo / "old.py").rename(repo / "new.py")
        (repo / "drop.py").unlink()
        self.assertEqual(self.send_impl_ready(2, cwd=repo, touched="old.py, new.py, drop.py").returncode, 0)

        sc2 = run_trio("scope", str(self.task), cwd=repo)
        self.assertEqual(sc2.returncode, 0, msg=sc2.stderr)
        self.assertIn("new.py", sc2.stdout)
        self.assertIn("old.py", sc2.stdout)
        self.assertIn("drop.py", sc2.stdout)

        f2 = self.make_findings(
            2,
            [
                {"id": "F1", "class": "init-err", "status": "fixed", "summary": "moved", "instances": [{"file": "old.py", "line": 1}], "evidence": "e"},
                {"id": "F2", "class": "new-file-err", "status": "open", "summary": "new file", "instances": [{"file": "new.py", "line": 2}], "evidence": "e"},
                {"id": "F3", "class": "deleted-file", "status": "open", "summary": "drop removed", "instances": [{"file": "drop.py", "line": 1}], "evidence": "e"},
            ],
        )
        r2 = self.send_verify_fail(2, f2, cwd=repo)
        self.assertEqual(r2.returncode, 0, msg=r2.stderr)

    def test_non_git_directory_skips_diff_checks_with_notice(self) -> None:
        self.init_default()
        self.assertEqual(self.send_impl_ready(1, cwd=self.root).returncode, 0)
        self.assertIsNone(self.read_state()["snapshots"]["0:1"])

        sc = run_trio("scope", str(self.task), cwd=self.root)
        self.assertEqual(sc.returncode, 0, msg=sc.stderr)
        self.assertIn("incremental review check is off", sc.stdout)

        f1 = self.make_findings(
            1,
            [{"id": "F1", "class": "err-a", "status": "open", "summary": "a", "instances": [{"file": "a.py", "line": 1}], "evidence": "e"}],
        )
        self.assertEqual(self.send_verify_fail(1, f1, cwd=self.root).returncode, 0)

        self.assertEqual(self.send_impl_ready(2, cwd=self.root).returncode, 0)
        self.assertIsNone(self.read_state()["snapshots"]["0:2"])

        # Carry-forward check STILL enforced even outside git
        f2_missing = self.make_findings(
            2,
            [{"id": "F2", "class": "err-b", "status": "open", "summary": "b", "instances": [{"file": "b.py", "line": 1}], "evidence": "e"}],
        )
        r_miss = self.send_verify_fail(2, f2_missing, cwd=self.root)
        self.assertEqual(r_miss.returncode, 2)
        self.assertIn("F1", r_miss.stderr)

        # New finding on arbitrary file/line allowed with notice when git diff is unavailable
        f2_ok = self.make_findings(
            2,
            [
                {"id": "F1", "class": "err-a", "status": "fixed", "summary": "a", "instances": [{"file": "a.py", "line": 1}], "evidence": "e"},
                {"id": "F2", "class": "err-b", "status": "open", "summary": "b", "instances": [{"file": "any.py", "line": 99}], "evidence": "e"},
            ],
        )
        r_ok = self.send_verify_fail(2, f2_ok, cwd=self.root)
        self.assertEqual(r_ok.returncode, 0, msg=r_ok.stderr)
        self.assertIn("incremental review check is off", r_ok.stdout)

    def _init_in_repo(self, repo: Path, *extra: str, task_dir: Path | None = None) -> Path:
        tdir = task_dir or self.task
        res = run_trio("init", str(tdir), "--goal", "Verify real git diff", *extra, cwd=repo)
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        return tdir

    def _make_note(
        self,
        sender: str,
        receiver: str,
        status: str = "READY",
        round_num: int = 1,
        max_rounds: int = 3,
        touched: str | None = None,
        extra_lines: str = "",
        task_dir: Path | None = None,
    ) -> str:
        tdir = task_dir or self.task
        (tdir / "logs").mkdir(parents=True, exist_ok=True)
        (tdir / "logs" / "work.log").write_text("ok\n", encoding="utf-8")
        lines = [f"[{sender} -> {receiver}] Status: {status} (Round {round_num}/{max_rounds})"]
        if status != "BLOCKED":
            lines.append("Principle: Minimal Diff - scoped change")
        lines.append("Conclusion: Step complete")
        lines.append("Pointers: logs/work.log")
        if touched is not None:
            lines.append(f"Touched: {touched}")
        if extra_lines:
            lines.extend(extra_lines.strip().splitlines())
        lines.append("Next: Continue")
        return "\n".join(lines) + "\n"

    def test_fb164_undeclared_change_rejected_and_state_untouched(self) -> None:
        """FB-164: undeclared change is rejected with ready-to-paste Touched and leaves state untouched."""
        repo = self.init_git_repo(initial_files={"a.py": "a = 1\n"})
        self._init_in_repo(repo)
        state_before = (self.task / "state.json").read_text(encoding="utf-8")
        base_before = json.loads(state_before)["diff_bases"][str(repo.resolve())]

        (repo / "a.py").write_text("a = 2\n", encoding="utf-8")
        res = self.send_impl_ready(1, cwd=repo)
        self.assertEqual(res.returncode, 2)
        self.assertIn("a.py", res.stderr)
        self.assertIn("Touched: a.py", res.stderr)
        self.assertIn("trio.py baseline", res.stderr)
        self.assertEqual((self.task / "state.json").read_text(encoding="utf-8"), state_before)
        self.assertEqual(list((self.task / "handoffs").iterdir()), [])
        self.assertEqual(self.read_state()["diff_bases"][str(repo.resolve())], base_before)

    def test_fb164_committed_before_handoff_still_caught(self) -> None:
        """FB-164: changes committed before handoff are still caught by the tree comparison."""
        repo = self.init_git_repo(initial_files={"a.py": "a = 1\n"})
        self._init_in_repo(repo)
        (repo / "a.py").write_text("a = 2\n", encoding="utf-8")
        subprocess.run(["git", "commit", "-qam", "commit before handoff"], cwd=str(repo), check=True)

        res = self.send_impl_ready(1, cwd=repo)
        self.assertEqual(res.returncode, 2)
        self.assertIn("a.py", res.stderr)

        res_ok = self.send_impl_ready(1, cwd=repo, touched="a.py")
        self.assertEqual(res_ok.returncode, 0, msg=res_ok.stderr)

    def test_fb164_actual_change_outside_own_rejected_despite_clean_touched(self) -> None:
        """FB-164: real diff outside sender Own globs is rejected even when Touched looks clean."""
        repo = self.init_git_repo(initial_files={"src/a.py": "a = 1\n", "infra/b.sh": "echo 1\n"})
        self._init_in_repo(repo, "--own", "impl=src/**", "--own", "env=infra/**")

        (repo / "src/a.py").write_text("a = 2\n", encoding="utf-8")
        (repo / "infra/b.sh").write_text("echo 2\n", encoding="utf-8")
        res = self.send_impl_ready(1, cwd=repo, touched="src/a.py")
        self.assertEqual(res.returncode, 2)
        self.assertIn("infra/b.sh", res.stderr)
        self.assertIn("src/**", res.stderr)
        self.assertIn("env", res.stderr)
        self.assertIn("real git diff", res.stderr)
        self.assertIn("trio.py baseline", res.stderr)

    def test_fb164_verifier_editing_impl_file_rejected_on_fail_and_ready(self) -> None:
        """FB-164: verifier that edits an implementation file is rejected on FAIL and READY -> human."""
        repo = self.init_git_repo(initial_files={"app.py": "a = 1\n"})
        self._init_in_repo(repo)

        (repo / "app.py").write_text("a = 2\n", encoding="utf-8")
        f1 = self.make_findings(1)
        r_fail = self.send_verify_fail(1, f1, cwd=repo)
        self.assertEqual(r_fail.returncode, 2)
        self.assertIn("app.py", r_fail.stderr)
        self.assertIn("real git diff", r_fail.stderr)

        (self.task / "accept.sh").write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
        (self.task / "accept.sh").chmod(0o755)
        self.assertEqual(run_trio("relock", str(self.task), "--note", "pass script", cwd=repo).returncode, 0)
        self.assertEqual(run_trio("accept", str(self.task), cwd=repo).returncode, 0)
        self.make_artifact("reports/final.md")
        ready = self._make_note("verify", "human", "READY")
        r_ready = run_trio("handoff", str(self.task), "-", input_text=ready, cwd=repo)
        self.assertEqual(r_ready.returncode, 2)
        self.assertIn("app.py", r_ready.stderr)
        self.assertIn("real git diff", r_ready.stderr)

    def test_fb164_sender_without_globs_touching_other_role_globs_rejected(self) -> None:
        """FB-164: sender without Own globs touching another non-verifier role's globs is rejected."""
        repo = self.init_git_repo(initial_files={"infra/setup.sh": "echo 1\n", "reports/readme.md": "hi\n"})
        self._init_in_repo(repo, "--own", "env=infra/**")

        (repo / "infra/setup.sh").write_text("echo 2\n", encoding="utf-8")
        res = self.send_impl_ready(1, cwd=repo, touched="infra/setup.sh")
        self.assertEqual(res.returncode, 2)
        self.assertIn("infra/setup.sh", res.stderr)
        self.assertIn("env", res.stderr)
        self.assertIn("real git diff", res.stderr)

        # Reverting infra/setup.sh and editing reports/readme.md (matches verifier's default reports/**) is allowed
        (repo / "infra/setup.sh").write_text("echo 1\n", encoding="utf-8")
        (repo / "reports/readme.md").write_text("updated\n", encoding="utf-8")
        res_ok = self.send_impl_ready(1, cwd=repo, touched="reports/readme.md")
        self.assertEqual(res_ok.returncode, 0, msg=res_ok.stderr)

    def test_fb164_touched_entry_without_actual_change_rejected(self) -> None:
        """FB-164: Touched entry or glob with no actual change since previous handoff is rejected."""
        repo = self.init_git_repo(initial_files={"app.py": "a = 1\n", "src/a.py": "x = 1\n"})
        self._init_in_repo(repo)

        res_file = self.send_impl_ready(1, cwd=repo, touched="app.py")
        self.assertEqual(res_file.returncode, 2)
        self.assertIn("app.py", res_file.stderr)
        self.assertIn("trio.py baseline", res_file.stderr)

        res_glob = self.send_impl_ready(1, cwd=repo, touched="src/**")
        self.assertEqual(res_glob.returncode, 2)
        self.assertIn("src/**", res_glob.stderr)

    def test_fb164_task_dir_and_gitignored_touched_entries_accepted(self) -> None:
        """FB-164: Touched entries inside task dir, outside repo, or gitignored are exempt."""
        repo = self.init_git_repo(initial_files={".gitignore": "build/\n*.tmp\n", "app.py": "a = 1\n"})
        inner_task = repo / ".trio-task"
        self._init_in_repo(repo, task_dir=inner_task)

        (repo / "build").mkdir()
        (repo / "build" / "out.log").write_text("ignored\n", encoding="utf-8")
        (repo / "scratch.tmp").write_text("ignored\n", encoding="utf-8")
        outside = self.root / "outside.txt"
        outside.write_text("out\n", encoding="utf-8")

        res = self.send_impl_ready(
            1,
            cwd=repo,
            task_dir=inner_task,
            touched=f".trio-task/logs/work.log, logs/work.log, build/out.log, scratch.tmp, {outside}",
        )
        self.assertEqual(res.returncode, 0, msg=res.stderr)

    def test_fb164_glob_and_directory_touched_entries_accepted(self) -> None:
        """FB-164: glob and trailing-slash directory Touched entries cover actual paths and pass Own check."""
        repo = self.init_git_repo(initial_files={"src/a.py": "1\n", "src/sub/b.py": "1\n"})
        self._init_in_repo(repo, "--own", "impl=src/**")

        (repo / "src/a.py").write_text("2\n", encoding="utf-8")
        (repo / "src/sub/b.py").write_text("2\n", encoding="utf-8")
        r1 = self.send_impl_ready(1, cwd=repo, touched="src/**")
        self.assertEqual(r1.returncode, 0, msg=r1.stderr)

        (repo / "src/sub/c.py").write_text("3\n", encoding="utf-8")
        note2 = self._make_note("impl", "env", "READY", touched="src/")
        r2 = run_trio("handoff", str(self.task), "-", input_text=note2, cwd=repo)
        self.assertEqual(r2.returncode, 0, msg=r2.stderr)

    def test_fb164_deletion_rename_and_non_ascii_filename(self) -> None:
        """FB-164: deletion, both sides of rename, and non-ASCII filename are checked via -z diff."""
        repo = self.init_git_repo(initial_files={"drop.py": "d\n", "old.py": "same content\n" * 5})
        self._init_in_repo(repo)

        (repo / "drop.py").unlink()
        (repo / "old.py").rename(repo / "new.py")
        (repo / "测试-café.py").write_text("x = 1\n", encoding="utf-8")

        r_miss = self.send_impl_ready(1, cwd=repo, touched="new.py, 测试-café.py")
        self.assertEqual(r_miss.returncode, 2)
        self.assertIn("drop.py", r_miss.stderr)
        self.assertIn("old.py", r_miss.stderr)

        r_ok = self.send_impl_ready(1, cwd=repo, touched="drop.py, old.py, new.py, 测试-café.py")
        self.assertEqual(r_ok.returncode, 0, msg=r_ok.stderr)

    def test_fb164_files_dirty_before_init_not_blamed(self) -> None:
        """FB-164: files already dirty or untracked at init are not blamed on later handoffs."""
        repo = self.init_git_repo(initial_files={"dirty.py": "1\n", "app.py": "1\n"})
        (repo / "dirty.py").write_text("pre-existing edit\n", encoding="utf-8")
        (repo / "untracked_before.txt").write_text("pre\n", encoding="utf-8")
        self._init_in_repo(repo)

        (repo / "app.py").write_text("2\n", encoding="utf-8")
        res = self.send_impl_ready(1, cwd=repo, touched="app.py")
        self.assertEqual(res.returncode, 0, msg=res.stderr)

    def test_fb164_second_handoff_only_covers_changes_since_first(self) -> None:
        """FB-164: second handoff covers only changes made after the first accepted handoff."""
        repo = self.init_git_repo(initial_files={"a.py": "1\n", "b.py": "1\n"})
        self._init_in_repo(repo)

        (repo / "a.py").write_text("2\n", encoding="utf-8")
        n1 = self._make_note("env", "impl", "READY", touched="a.py")
        self.assertEqual(run_trio("handoff", str(self.task), "-", input_text=n1, cwd=repo).returncode, 0)

        (repo / "b.py").write_text("2\n", encoding="utf-8")
        r_stale = self.send_impl_ready(1, cwd=repo, touched="a.py, b.py")
        self.assertEqual(r_stale.returncode, 2)
        self.assertIn("a.py", r_stale.stderr)

        r_ok = self.send_impl_ready(1, cwd=repo, touched="b.py")
        self.assertEqual(r_ok.returncode, 0, msg=r_ok.stderr)

    def test_fb164_rejected_handoff_can_be_corrected_and_resent(self) -> None:
        """FB-164: rejected handoff can be fixed with an honest Touched line and resent cleanly."""
        repo = self.init_git_repo(initial_files={"a.py": "1\n"})
        self._init_in_repo(repo)
        (repo / "a.py").write_text("2\n", encoding="utf-8")

        r1 = self.send_impl_ready(1, cwd=repo)
        self.assertEqual(r1.returncode, 2)

        r2 = self.send_impl_ready(1, cwd=repo, touched="a.py")
        self.assertEqual(r2.returncode, 0, msg=r2.stderr)
        self.assertIn("001-impl-verify-READY.md", r2.stdout)

    def test_fb164_ping_pong_uses_actual_files_even_when_declared_via_glob(self) -> None:
        """FB-164: ping-pong tracks real changed files from the diff even when declared via a glob."""
        repo = self.init_git_repo(initial_files={"src/shared.py": "0\n"})
        self._init_in_repo(repo)

        seq = [("env", "impl", "1\n"), ("impl", "env", "2\n"), ("env", "impl", "3\n")]
        for idx, (src, dst, content) in enumerate(seq, start=1):
            (repo / "src/shared.py").write_text(content, encoding="utf-8")
            note = self._make_note(src, dst, "READY", touched="src/**")
            res = run_trio("handoff", str(self.task), "-", input_text=note, cwd=repo)
            expected_rc = 3 if idx == 3 else 0
            self.assertEqual(res.returncode, expected_rc, msg=res.stderr + res.stdout)
            if idx == 3:
                self.assertIn("ping-pong on src/shared.py between env and impl", res.stdout)

    def test_fb164_blocked_passes_and_does_not_move_baseline(self) -> None:
        """FB-164: BLOCKED skips diff check and leaves diff_bases unchanged across BLOCKED and resume."""
        repo = self.init_git_repo(initial_files={"infra/a.sh": "1\n"})
        self._init_in_repo(repo, "--own", "env=infra/**", "--own", "impl=src/**")
        base_before = self.read_state()["diff_bases"][str(repo.resolve())]

        (repo / "infra/a.sh").write_text("2\n", encoding="utf-8")
        blk = self._make_note("impl", "human", "BLOCKED")
        r_blk = run_trio("handoff", str(self.task), "-", input_text=blk, cwd=repo)
        self.assertEqual(r_blk.returncode, 3, msg=r_blk.stderr)
        self.assertEqual(self.read_state()["diff_bases"][str(repo.resolve())], base_before)

        r_res = run_trio("resume", str(self.task), "--note", "env will review", cwd=repo)
        self.assertEqual(r_res.returncode, 0, msg=r_res.stderr)
        self.assertEqual(self.read_state()["diff_bases"][str(repo.resolve())], base_before)

        # Changes are still unaccounted for on the next handoff
        n_miss = self._make_note("env", "impl", "READY")
        self.assertEqual(run_trio("handoff", str(self.task), "-", input_text=n_miss, cwd=repo).returncode, 2)
        n_ok = self._make_note("env", "impl", "READY", touched="infra/a.sh")
        self.assertEqual(run_trio("handoff", str(self.task), "-", input_text=n_ok, cwd=repo).returncode, 0)

    def test_fb164_baseline_needs_note_and_clears_difference(self) -> None:
        """FB-164: baseline subcommand requires non-empty note, clears diff, and preserves history compatibility."""
        repo = self.init_git_repo(initial_files={"a.py": "1\n"})
        self._init_in_repo(repo)

        r_empty = run_trio("baseline", str(self.task), "--note", "   ", cwd=repo)
        self.assertEqual(r_empty.returncode, 2)

        (repo / "a.py").write_text("human edit\n", encoding="utf-8")
        self.assertEqual(self.send_impl_ready(1, cwd=repo).returncode, 2)

        r_base = run_trio("baseline", str(self.task), "--note", "human hotfix", cwd=repo)
        self.assertEqual(r_base.returncode, 0, msg=r_base.stderr)
        state = self.read_state()
        entry = state["history"][-1]
        self.assertEqual(entry["type"], "baseline")
        self.assertEqual(entry["from"], "human")
        self.assertEqual(entry["note"], "human hotfix")
        self.assertEqual(len(entry["tree"]), 40)
        self.assertIn("ts", entry)

        # status, numbering, and epochs remain intact
        st = run_trio("status", str(self.task), cwd=repo)
        self.assertEqual(st.returncode, 0, msg=st.stderr)
        r_ok = self.send_impl_ready(1, cwd=repo)
        self.assertEqual(r_ok.returncode, 0, msg=r_ok.stderr)
        self.assertIn("001-impl-verify-READY.md", r_ok.stdout)

    def test_fb164_old_state_without_diff_bases(self) -> None:
        """FB-164: legacy state.json without diff_bases prints notice, records baseline, and enforces next handoff."""
        repo = self.init_git_repo(initial_files={"a.py": "1\n", "b.py": "1\n"})
        self._init_in_repo(repo)
        state = self.read_state()
        del state["diff_bases"]
        del state["repo_root"]
        (self.task / "state.json").write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")

        (repo / "a.py").write_text("2\n", encoding="utf-8")
        n1 = self._make_note("env", "impl", "READY")
        r1 = run_trio("handoff", str(self.task), "-", input_text=n1, cwd=repo)
        self.assertEqual(r1.returncode, 0, msg=r1.stderr)
        self.assertIn("notice:", r1.stdout)
        self.assertIn(str(repo.resolve()), self.read_state()["diff_bases"])

        (repo / "b.py").write_text("2\n", encoding="utf-8")
        self.assertEqual(self.send_impl_ready(1, cwd=repo).returncode, 2)
        self.assertEqual(self.send_impl_ready(1, cwd=repo, touched="b.py").returncode, 0)

    def test_fb164_handoff_from_non_git_cwd_checked_via_repo_root(self) -> None:
        """FB-164: handoff invoked from a non-git cwd still checks the repo recorded in state.repo_root."""
        repo = self.init_git_repo(initial_files={"a.py": "1\n"})
        self._init_in_repo(repo)
        (repo / "a.py").write_text("2\n", encoding="utf-8")

        r_bad = self.send_impl_ready(1, cwd=self.root)
        self.assertEqual(r_bad.returncode, 2)
        self.assertIn("a.py", r_bad.stderr)

        r_ok = self.send_impl_ready(1, cwd=self.root, touched="a.py")
        self.assertEqual(r_ok.returncode, 0, msg=r_ok.stderr)

    def test_fb164_second_worktree(self) -> None:
        """FB-164: second worktree only blames paths differing from base_tree and other recorded baselines."""
        repo = self.init_git_repo(initial_files={"a.py": "1\n", "b.py": "1\n"})
        self._init_in_repo(repo)

        # Handoff 1 in main worktree commits a.py
        (repo / "a.py").write_text("2\n", encoding="utf-8")
        subprocess.run(["git", "commit", "-qam", "edit a"], cwd=str(repo), check=True)
        n1 = self._make_note("env", "impl", "READY", touched="a.py")
        self.assertEqual(run_trio("handoff", str(self.task), "-", input_text=n1, cwd=repo).returncode, 0)

        # Second worktree created from HEAD (contains a.py=2), edits only b.py
        wt2 = self.root / "wt2"
        subprocess.run(
            ["git", "worktree", "add", "-b", "wt2-branch", str(wt2)],
            cwd=str(repo),
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        try:
            (wt2 / "b.py").write_text("2\n", encoding="utf-8")
            r_miss = self.send_impl_ready(1, cwd=wt2)
            self.assertEqual(r_miss.returncode, 2)
            self.assertIn("b.py", r_miss.stderr)
            self.assertNotIn("a.py", r_miss.stderr)

            r_ok = self.send_impl_ready(1, cwd=wt2, touched="b.py")
            self.assertEqual(r_ok.returncode, 0, msg=r_ok.stderr)
            self.assertIn(str(wt2.resolve()), self.read_state()["diff_bases"])
        finally:
            subprocess.run(
                ["git", "worktree", "remove", "--force", str(wt2)],
                cwd=str(repo),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )

    def test_fb164_non_git_task_keeps_working_with_notice(self) -> None:
        """FB-164: task initialized outside git keeps working with a one-line notice."""
        self.init_default()
        state = self.read_state()
        self.assertIsNone(state["repo_root"])
        self.assertEqual(state["diff_bases"], {})

        n1 = self._make_note("env", "impl", "READY", touched="anything.py")
        r1 = run_trio("handoff", str(self.task), "-", input_text=n1, cwd=self.root)
        self.assertEqual(r1.returncode, 0, msg=r1.stderr)
        self.assertIn("notice:", r1.stdout)
        self.assertIn("anything.py", self.read_state()["touches"])

    def test_fb164_path_cap_and_broken_baseline_error(self) -> None:
        """FB-164: error path lists cap at 10 plus '... and N more'; bad baseline points to trio.py baseline."""
        repo = self.init_git_repo(initial_files={"a.py": "1\n"})
        self._init_in_repo(repo)
        for i in range(12):
            (repo / f"f{i:02d}.py").write_text(f"{i}\n", encoding="utf-8")
        r_cap = self.send_impl_ready(1, cwd=repo)
        self.assertEqual(r_cap.returncode, 2)
        self.assertIn("... and 2 more", r_cap.stderr)

        # Corrupt recorded baseline -> die pointing to trio.py baseline
        state = self.read_state()
        state["diff_bases"][str(repo.resolve())] = "0" * 40
        (self.task / "state.json").write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
        r_bad = self.send_impl_ready(1, cwd=repo, touched="f*.py")
        self.assertEqual(r_bad.returncode, 2)
        self.assertIn("trio.py baseline", r_bad.stderr)

        # Task initialized in git, but snapshot cannot be taken -> die (never downgrade silently)
        state["repo_root"] = str(self.root / "missing-repo")
        (self.task / "state.json").write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
        r_nogit = self.send_impl_ready(1, cwd=self.root)
        self.assertEqual(r_nogit.returncode, 2)
        self.assertIn("where git works", r_nogit.stderr)

    def test_task_dir_at_repo_root_is_refused(self) -> None:
        """FB-164: state.json at the repo root would make every later handoff look like an undeclared change."""
        repo = self.init_git_repo()
        res = run_trio("init", ".", "--goal", "g", cwd=repo)
        self.assertEqual(res.returncode, 2)
        self.assertIn("cannot be the repository root", res.stderr)
        self.assertFalse((repo / "state.json").exists())


if __name__ == "__main__":
    unittest.main()
