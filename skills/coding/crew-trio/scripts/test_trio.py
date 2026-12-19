#!/usr/bin/env python3
"""Unit tests for skills/coding/crew-trio/scripts/trio.py."""

from __future__ import annotations

import json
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
        for rel in ("goal.md", "state.json", "roles/env.md", "roles/impl.md", "roles/verify.md"):
            self.assertTrue((self.task / rel).is_file(), f"missing {rel}")
        for d in ("handoffs", "logs", "reports"):
            self.assertTrue((self.task / d).is_dir(), f"missing {d}")

        state = self.read_state()
        self.assertEqual(state["roles"], ["env", "impl", "verify"])
        self.assertEqual(state["own"]["impl"], ["src/**"])
        self.assertEqual(state["own"]["env"], ["infra/*"])
        self.assertEqual(state["round"], 1)
        self.assertEqual(state["max_rounds"], 3)
        self.assertEqual(state["status"], "OPEN")

        impl_card = (self.task / "roles/impl.md").read_text(encoding="utf-8")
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
            "Conclusion: Ok",
            "Pointers: logs/a.log",
            "Evidence:",
        ] + [f"- item {i}" for i in range(12)] + ["Next: Go"]
        res = run_trio("handoff", str(self.task), "-", input_text="\n".join(lines), cwd=self.root)
        self.assertEqual(res.returncode, 2)
        self.assertIn("non-empty lines", res.stderr)

    def test_reject_over_5_evidence_lines(self) -> None:
        self.init_default()
        self.make_artifact("logs/a.log")
        note = (
            "[env -> impl] Status: READY (Round 1/3)\n"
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
            "Conclusion: Ok\n"
            "Pointers: reports/missing.md\n"
            "Next: Go\n"
        )
        res = run_trio("handoff", str(self.task), "-", input_text=missing, cwd=self.root)
        self.assertEqual(res.returncode, 2)
        self.assertIn("write the artifact to disk first", res.stderr.lower())

        # Existing cwd-relative path + SHA + URL + bare id all accepted
        cwd_file = self.root / "note.txt"
        cwd_file.write_text("hi\n", encoding="utf-8")
        ok = (
            "[env -> impl] Status: READY (Round 1/3)\n"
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
        zh = (
            "[env -> impl] 状态：READY（Round 1/3）\n"
            "结论：环境已就绪\n"
            "产物/指针：logs/a.log，abcdef12\n"
            "关键证据：\n"
            "- 已验证依赖\n"
            "改动：logs/a.log\n"
            "下一步请求：开始实现\n"
        )
        res = run_trio("handoff", str(self.task), "-", input_text=zh, cwd=self.root)
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        self.assertIn("001-env-impl-READY.md", res.stdout)

    def test_three_fails_block_then_resume(self) -> None:
        self.init_default()
        self.make_artifact("reports/fail.md")
        for r in (1, 2):
            note = (
                f"[verify -> impl] Status: FAIL (Round {r}/3)\n"
                f"Conclusion: Failure {r}\n"
                "Pointers: reports/fail.md\n"
                "Next: Fix issue\n"
            )
            res = run_trio("handoff", str(self.task), "-", input_text=note, cwd=self.root)
            self.assertEqual(res.returncode, 0, msg=res.stderr)

        note3 = (
            "[verify -> impl] Status: FAIL (Round 3/3)\n"
            "Conclusion: Failure 3\n"
            "Pointers: reports/fail.md\n"
            "Next: Fix issue\n"
        )
        res3 = run_trio("handoff", str(self.task), "-", input_text=note3, cwd=self.root)
        self.assertEqual(res3.returncode, 3, msg=res3.stderr)
        self.assertIn("STOP:", res3.stdout)
        self.assertIn("no convergence after 3 rounds", res3.stdout)

        # Subsequent handoff rejected while BLOCKED
        blocked_try = run_trio("handoff", str(self.task), "-", input_text=note3, cwd=self.root)
        self.assertEqual(blocked_try.returncode, 2)
        self.assertIn("resume", blocked_try.stderr)

        # Resume reopens at round 1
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
        from_impl = (
            "[impl -> human] Status: READY (Round 1/3)\n"
            "Conclusion: Self approved\n"
            "Pointers: reports/final.md\n"
            "Next: Close\n"
        )
        res_bad = run_trio("handoff", str(self.task), "-", input_text=from_impl, cwd=self.root)
        self.assertEqual(res_bad.returncode, 2)
        self.assertIn("only the verifier can close the goal", res_bad.stderr)

        from_verify = (
            "[verify -> human] Status: READY (Round 1/3)\n"
            "Conclusion: All checks passed\n"
            "Pointers: reports/final.md\n"
            "Next: Done\n"
        )
        res_ok = run_trio("handoff", str(self.task), "-", input_text=from_verify, cwd=self.root)
        self.assertEqual(res_ok.returncode, 0, msg=res_ok.stderr)
        self.assertEqual(self.read_state()["status"], "DONE")

        # BLOCKED to non-human rejected on a fresh task
        t2 = self.root / "task2"
        run_trio("init", str(t2), "--goal", "Custom verifier", "--roles", "build,audit", "--verifier", "audit", cwd=self.root)
        (t2 / "reports").mkdir(exist_ok=True)
        (t2 / "reports/a.md").write_text("ok\n", encoding="utf-8")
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
        self.assertEqual(len(out_lines), 6)  # exit/log header + 5 tail lines
        self.assertIn("line4", r_ok.stdout)
        self.assertNotIn("line3", r_ok.stdout)
        full_log = (self.task / "logs/tailtest.log").read_text(encoding="utf-8")
        self.assertIn("line1", full_log)
        self.assertIn("line8", full_log)

        r_fail = run_trio("run", str(self.task), "failtest", "--", sys.executable, "-c", "import sys; sys.exit(7)", cwd=self.root)
        self.assertEqual(r_fail.returncode, 7)


if __name__ == "__main__":
    unittest.main()
