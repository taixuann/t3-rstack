#!/usr/bin/env python3
"""Tests for skills/research-mode/scripts/t3_threads.py."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "skills/research-mode/scripts/t3_threads.py"


def run_cli(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
    )


def git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=True,
    )


class TestT3ThreadsCLI(unittest.TestCase):
    def test_init_set_get_show_lifecycle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "proj-a"
            proj.mkdir()

            res = run_cli(
                "init",
                "--project",
                str(proj),
                "--env-id",
                "env-local-1",
                "--group-id",
                "11111111-2222-3333-4444-555555555555",
                "--group-name",
                "PDA Memristor",
            )
            self.assertEqual(res.returncode, 0, res.stderr)

            reg = proj / ".rstack/threads.yaml"
            self.assertTrue(reg.is_file())
            data = yaml.safe_load(reg.read_text(encoding="utf-8"))
            self.assertEqual(
                data,
                {
                    "schema_version": "1.0",
                    "environment_id": "env-local-1",
                    "group": {
                        "id": "11111111-2222-3333-4444-555555555555",
                        "name": "PDA Memristor",
                    },
                    "roles": {
                        "hub": None,
                        "lab_docs": None,
                        "lab_analysis": None,
                        "writing": None,
                        "playbook_control": None,
                    },
                    "reports": {},
                },
            )

            # init refuses to overwrite without --force
            dup = run_cli(
                "init",
                "--project",
                str(proj),
                "--env-id",
                "env-2",
                "--group-id",
                "gid-2",
                "--group-name",
                "Other",
            )
            self.assertNotEqual(dup.returncode, 0)

            # get on unset role returns null
            g_unset = run_cli("get", "--project", str(proj), "hub")
            self.assertEqual(g_unset.returncode, 0, g_unset.stderr)
            self.assertEqual(g_unset.stdout.strip(), "null")

            # set-role for all valid roles
            for role, tid in (
                ("hub", "thr-hub-1"),
                ("lab_analysis", "thr-lab-2"),
                ("writing", "thr-write-3"),
                ("playbook_control", "thr-pbc-4"),
            ):
                sr = run_cli("set-role", "--project", str(proj), role, tid)
                self.assertEqual(sr.returncode, 0, sr.stderr)
                gr = run_cli("get", "--project", str(proj), role)
                self.assertEqual(gr.returncode, 0, gr.stderr)
                self.assertEqual(gr.stdout.strip(), tid)

            # invalid role fails
            bad_role = run_cli("set-role", "--project", str(proj), "invalid_role", "thr-x")
            self.assertNotEqual(bad_role.returncode, 0)

            # clearing a role with 'null' resets to None
            clr = run_cli("set-role", "--project", str(proj), "playbook_control", "null")
            self.assertEqual(clr.returncode, 0, clr.stderr)
            self.assertEqual(
                run_cli("get", "--project", str(proj), "playbook_control").stdout.strip(),
                "null",
            )

            # set-report and get
            srep = run_cli("set-report", "--project", str(proj), "iv-baseline", "thr-rep-9")
            self.assertEqual(srep.returncode, 0, srep.stderr)
            grep = run_cli("get", "--project", str(proj), "iv-baseline")
            self.assertEqual(grep.returncode, 0, grep.stderr)
            self.assertEqual(grep.stdout.strip(), "thr-rep-9")

            # get unknown key fails
            g_bad = run_cli("get", "--project", str(proj), "nonexistent")
            self.assertNotEqual(g_bad.returncode, 0)

            # show includes group, env, roles, and reports
            shown = run_cli("show", "--project", str(proj))
            self.assertEqual(shown.returncode, 0, shown.stderr)
            out = shown.stdout
            self.assertIn("env-local-1", out)
            self.assertIn("PDA Memristor", out)
            self.assertIn("thr-hub-1", out)
            self.assertIn("thr-lab-2", out)
            self.assertIn("thr-write-3", out)
            self.assertIn("iv-baseline: thr-rep-9", out)

            # check passes outside git repo
            chk = run_cli("check", "--project", str(proj))
            self.assertEqual(chk.returncode, 0, chk.stderr)

            # --force overwrites existing registry
            forced = run_cli(
                "init",
                "--project",
                str(proj),
                "--env-id",
                "env-2",
                "--group-id",
                "gid-2",
                "--group-name",
                "Reset Group",
                "--force",
            )
            self.assertEqual(forced.returncode, 0, forced.stderr)
            self.assertEqual(
                run_cli("get", "--project", str(proj), "hub").stdout.strip(), "null"
            )

    def test_check_requires_gitignore_in_git_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            repo.mkdir()
            git(repo, "init")

            init_res = run_cli(
                "init",
                "--project",
                str(repo),
                "--env-id",
                "env-1",
                "--group-id",
                "00000000-0000-0000-0000-000000000001",
                "--group-name",
                "Git Test",
            )
            self.assertEqual(init_res.returncode, 0, init_res.stderr)

            # Must FAIL while .rstack/threads.yaml is NOT git-ignored
            fail_res = run_cli("check", "--project", str(repo))
            self.assertNotEqual(
                fail_res.returncode,
                0,
                "check must fail when .rstack/threads.yaml is not git-ignored",
            )
            self.assertIn("not git-ignored", fail_res.stderr.lower())

            # Add to .gitignore -> check must PASS
            (repo / ".gitignore").write_text(".rstack/threads.yaml\n", encoding="utf-8")
            pass_res = run_cli("check", "--project", str(repo))
            self.assertEqual(pass_res.returncode, 0, pass_res.stderr)

            # If force-tracked in git index, check must FAIL again
            git(repo, "add", "-f", ".rstack/threads.yaml")
            tracked_res = run_cli("check", "--project", str(repo))
            self.assertNotEqual(tracked_res.returncode, 0)
            self.assertIn("tracked", tracked_res.stderr.lower())

    def test_check_nested_project_in_parent_git_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "workspace"
            proj = ws / "projects/demo"
            proj.mkdir(parents=True)
            git(ws, "init")

            res = run_cli(
                "init",
                "--project",
                str(proj),
                "--env-id",
                "env-1",
                "--group-id",
                "00000000-0000-0000-0000-000000000002",
                "--group-name",
                "Nested Test",
            )
            self.assertEqual(res.returncode, 0, res.stderr)

            self.assertNotEqual(run_cli("check", "--project", str(proj)).returncode, 0)
            (ws / ".gitignore").write_text(".rstack/\n", encoding="utf-8")
            ok = run_cli("check", "--project", str(proj))
            self.assertEqual(ok.returncode, 0, ok.stderr)

    def test_check_rejects_invalid_schema(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "bad"
            (proj / ".rstack").mkdir(parents=True)

            # Missing file
            self.assertNotEqual(run_cli("check", "--project", str(proj)).returncode, 0)

            # Invalid YAML
            reg = proj / ".rstack/threads.yaml"
            reg.write_text("schema_version: [\n", encoding="utf-8")
            self.assertNotEqual(run_cli("check", "--project", str(proj)).returncode, 0)

            # Wrong schema_version (float 1.0 instead of string "1.0")
            reg.write_text(
                yaml.safe_dump(
                    {
                        "schema_version": 1.0,
                        "environment_id": "env-1",
                        "group": {"id": "gid", "name": "Test"},
                        "roles": {
                            "hub": None,
                            "lab_analysis": None,
                            "writing": None,
                            "playbook_control": None,
                        },
                        "reports": {},
                    }
                ),
                encoding="utf-8",
            )
            self.assertNotEqual(run_cli("check", "--project", str(proj)).returncode, 0)


if __name__ == "__main__":
    unittest.main()
