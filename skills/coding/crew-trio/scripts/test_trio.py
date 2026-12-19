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
            note = (
                f"[verify -> impl] Status: FAIL (Round {r}/3)\n"
                "Principle: Prove It Works - accept.sh exited non-zero\n"
                f"Conclusion: Failure {r}\n"
                "Pointers: reports/fail.md\n"
                "Next: Fix issue\n"
            )
            res = run_trio("handoff", str(self.task), "-", input_text=note, cwd=self.root)
            self.assertEqual(res.returncode, 0, msg=res.stderr)
            if r == 2:
                self.assertIn("Attack the Premise", res.stdout)

        acc3 = run_trio("accept", str(self.task), cwd=self.root)
        self.assertEqual(acc3.returncode, 1)
        note3 = (
            "[verify -> impl] Status: FAIL (Round 3/3)\n"
            "Principle: Prove It Works - accept.sh still failing\n"
            "Conclusion: Failure 3\n"
            "Pointers: reports/fail.md\n"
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

        fail = (
            "[verify -> impl] Status: FAIL (Round 1/3)\n"
            "Principle: Prove It Works - accept failed\n"
            "Conclusion: Failed\n"
            "Pointers: reports/v.md\n"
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
            fail = (
                f"[verify -> impl] Status: FAIL (Round {r}/3)\n"
                "Principle: Prove It Works - accept.sh failed\n"
                f"Conclusion: Fail {r}\n"
                "Pointers: reports/fail.md\n"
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


if __name__ == "__main__":
    unittest.main()
