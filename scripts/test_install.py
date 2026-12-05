"""Tests for scripts/install.sh dangling symlink cleanup and skill installation."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
INSTALL_SH = REPO_ROOT / "scripts" / "install.sh"
ARCHIVED_SKILLS = (
    "algorithmic-art",
    "canvas-design",
    "theme-factory",
    "web-artifacts-builder",
    "jev-prefilter",
)


def _make_env(tmp_path: Path) -> tuple[dict[str, str], dict[str, Path]]:
    dirs = {
        "agents": tmp_path / "agents_skills",
        "cc": tmp_path / "cc_skills",
        "gemini": tmp_path / "gemini_skills",
        "legacy_config": tmp_path / "legacy_config",
    }
    for d in (dirs["agents"], dirs["cc"], dirs["gemini"]):
        d.mkdir(parents=True, exist_ok=True)

    env = os.environ.copy()
    env.update(
        {
            "HOME": str(tmp_path / "home"),
            "AGENTS_SKILLS_DIR": str(dirs["agents"]),
            "CC_SKILLS_DIR": str(dirs["cc"]),
            "GEMINI_SKILLS_DIR": str(dirs["gemini"]),
            "CC_CLAUDE_FILE": str(tmp_path / "claude" / "CLAUDE.md"),
            "CODEX_AGENTS_FILE": str(tmp_path / "codex" / "AGENTS.md"),
            "GEMINI_AGENTS_FILE": str(tmp_path / "gemini" / "GEMINI.md"),
            "AGENT_SKILLS_HOME": str(dirs["legacy_config"]),
        }
    )
    return env, dirs


def _seed_dangling_and_preserved(dirs: dict[str, Path]) -> tuple[list[Path], list[Path], list[Path]]:
    repo_dangling = [
        dirs["agents"] / "retired-skill",
        dirs["cc"] / "retired-skill",
        dirs["gemini"] / "retired-skill",
        dirs["cc"] / "direct-retired",
    ]
    (dirs["agents"] / "retired-skill").symlink_to(REPO_ROOT / "skills" / "design" / "retired-skill")
    (dirs["cc"] / "retired-skill").symlink_to(dirs["agents"] / "retired-skill")
    (dirs["gemini"] / "retired-skill").symlink_to(dirs["agents"] / "retired-skill")
    (dirs["cc"] / "direct-retired").symlink_to(REPO_ROOT / "skills" / "coding" / "direct-retired")

    external_dangling = [
        dirs["agents"] / "ext-dangling",
        dirs["cc"] / "ext-dangling",
    ]
    (dirs["agents"] / "ext-dangling").symlink_to(Path("/nonexistent/external/skill"))
    (dirs["cc"] / "ext-dangling").symlink_to(dirs["agents"] / "ext-dangling")

    real_dirs = [
        dirs["agents"] / "real-dir",
        dirs["cc"] / "real-dir",
    ]
    for rd in real_dirs:
        rd.mkdir()
        (rd / "marker.txt").write_text("keep", encoding="utf-8")

    return repo_dangling, external_dangling, real_dirs


def test_install_removes_dangling_repo_symlinks_only(tmp_path: Path) -> None:
    env, dirs = _make_env(tmp_path)
    repo_dangling, external_dangling, real_dirs = _seed_dangling_and_preserved(dirs)

    res = subprocess.run(
        [str(INSTALL_SH), "all"],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, res.stderr

    for link in repo_dangling:
        assert not link.is_symlink() and not link.exists(), f"expected removal of {link}"
        assert f"removed dangling symlink {link}" in res.stdout

    for link in external_dangling:
        assert link.is_symlink(), f"external dangling link should remain: {link}"

    for rd in real_dirs:
        assert rd.is_dir() and not rd.is_symlink()
        assert (rd / "marker.txt").read_text(encoding="utf-8") == "keep"

    for key in ("agents", "cc", "gemini"):
        assert (dirs[key] / "working-rules").is_symlink()
        for archived in ARCHIVED_SKILLS:
            assert not (dirs[key] / archived).exists() and not (dirs[key] / archived).is_symlink()


def test_install_dry_run_preserves_dangling_symlinks(tmp_path: Path) -> None:
    env, dirs = _make_env(tmp_path)
    repo_dangling, external_dangling, _ = _seed_dangling_and_preserved(dirs)

    res = subprocess.run(
        [str(INSTALL_SH), "--dry-run", "all"],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, res.stderr

    for link in repo_dangling + external_dangling:
        assert link.is_symlink(), f"dry-run must preserve {link}"

    for link in repo_dangling:
        assert f"rm {link}" in res.stdout
