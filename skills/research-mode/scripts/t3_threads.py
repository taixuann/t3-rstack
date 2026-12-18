#!/usr/bin/env python3
"""Manage a project's local git-ignored T3 thread registry (.rstack/threads.yaml).

Usage:
  t3_threads.py init --project DIR --env-id ID --group-id GID --group-name NAME [--force]
  t3_threads.py set-role --project DIR ROLE THREAD_ID
  t3_threads.py set-report --project DIR SLUG THREAD_ID
  t3_threads.py get --project DIR ROLE_OR_REPORT
  t3_threads.py show --project DIR
  t3_threads.py check --project DIR
  t3_threads.py --selftest
"""
import argparse
import contextlib
import io
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

SCHEMA_VERSION = "1.0"
ROLES = ("hub", "lab_docs", "lab_analysis", "writing", "playbook_control")
TOP_KEYS = ("schema_version", "environment_id", "group", "roles", "reports")
REGISTRY_REL = Path(".rstack") / "threads.yaml"

# Single source of truth for playbook ownership; SKILL.md points here instead of repeating it.
PLAYBOOK_OWNER = {
    "hub": ("report init", "project admin", "brainstorming", "literature review", "inquiry", "custom view"),
    "lab_docs": ("experimental design", "experiment log", "raw intake"),
    "lab_analysis": ("analysis plan", "analysis run", "analysis review", "analysis reconcile", "package results"),
    "writing": ("paper preparation", "paper writing", "paper critique", "paper reconcile", "paper package",
                "presentation", "peer review", "reviewer response"),
    "playbook_control": ("playbook-control", "correct", "reflect", "statechart", "skill-creator"),
}


def registry_path(project: str | Path) -> Path:
    return Path(project).resolve() / REGISTRY_REL


def _is_nonempty_str(val: object) -> bool:
    return isinstance(val, str) and bool(val.strip())


def validate_data(data: object) -> list[str]:
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["threads.yaml must be a YAML mapping"]

    missing_top = [k for k in TOP_KEYS if k not in data]
    extra_top = [k for k in data if k not in TOP_KEYS]
    if missing_top:
        errors.append(f"missing top-level keys: {', '.join(missing_top)}")
    if extra_top:
        errors.append(f"unexpected top-level keys: {', '.join(extra_top)}")

    if "schema_version" in data and data["schema_version"] != SCHEMA_VERSION:
        errors.append(
            f"schema_version must be {SCHEMA_VERSION!r}, got {data['schema_version']!r}"
        )

    if "environment_id" in data and not _is_nonempty_str(data["environment_id"]):
        errors.append("environment_id must be a non-empty string")

    if "group" in data:
        group = data["group"]
        if not isinstance(group, dict):
            errors.append("group must be a mapping with keys: id, name")
        else:
            missing_g = [k for k in ("id", "name") if k not in group]
            extra_g = [k for k in group if k not in ("id", "name")]
            if missing_g:
                errors.append(f"group missing keys: {', '.join(missing_g)}")
            if extra_g:
                errors.append(f"group has unexpected keys: {', '.join(extra_g)}")
            for k in ("id", "name"):
                if k in group and not _is_nonempty_str(group[k]):
                    errors.append(f"group.{k} must be a non-empty string")

    if "roles" in data:
        roles = data["roles"]
        if not isinstance(roles, dict):
            errors.append("roles must be a mapping")
        else:
            missing_r = [r for r in ROLES if r not in roles]
            extra_r = [r for r in roles if r not in ROLES]
            if missing_r:
                errors.append(f"roles missing keys: {', '.join(missing_r)}")
            if extra_r:
                errors.append(f"roles has unexpected keys: {', '.join(extra_r)}")
            for r in ROLES:
                if r in roles:
                    val = roles[r]
                    if val is not None and not _is_nonempty_str(val):
                        errors.append(
                            f"roles.{r} must be a non-empty string or null, got {val!r}"
                        )

    if "reports" in data:
        reports = data["reports"]
        if not isinstance(reports, dict):
            errors.append("reports must be a mapping")
        else:
            for slug, tid in reports.items():
                if not _is_nonempty_str(slug):
                    errors.append(f"reports key must be a non-empty string, got {slug!r}")
                if not _is_nonempty_str(tid):
                    errors.append(
                        f"reports.{slug} must be a non-empty string, got {tid!r}"
                    )

    return errors


def load_registry(project: Path) -> dict:
    path = registry_path(project)
    if not path.is_file():
        raise ValueError(f"missing registry file: {path}")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ValueError(f"invalid YAML in {path}: {exc}") from exc
    errs = validate_data(data)
    if errs:
        raise ValueError("; ".join(errs))
    return data


def save_registry(project: Path, data: dict) -> Path:
    path = registry_path(project)
    path.parent.mkdir(parents=True, exist_ok=True)
    rendered = yaml.safe_dump(data, sort_keys=False, default_flow_style=False)
    path.write_text(rendered, encoding="utf-8")
    return path


def git_status(project: Path) -> tuple[bool, bool, bool]:
    """Return (in_git_repo, is_tracked, is_ignored) for .rstack/threads.yaml."""
    resolved = project.resolve()
    rev = subprocess.run(
        ["git", "-C", str(resolved), "rev-parse", "--is-inside-work-tree"],
        capture_output=True,
        text=True,
    )
    if rev.returncode != 0 or rev.stdout.strip() != "true":
        return False, False, False

    rel = REGISTRY_REL.as_posix()
    tracked = subprocess.run(
        ["git", "-C", str(resolved), "ls-files", "--error-unmatch", rel],
        capture_output=True,
        text=True,
    )
    ignored = subprocess.run(
        ["git", "-C", str(resolved), "check-ignore", "-q", rel],
        capture_output=True,
        text=True,
    )
    return True, tracked.returncode == 0, ignored.returncode == 0


def cmd_init(args: argparse.Namespace) -> int:
    project = Path(args.project).resolve()
    if not project.is_dir():
        print(f"error: project directory does not exist: {project}", file=sys.stderr)
        return 1
    for flag, val in (
        ("--env-id", args.env_id),
        ("--group-id", args.group_id),
        ("--group-name", args.group_name),
    ):
        if not _is_nonempty_str(val):
            print(f"error: {flag} must be a non-empty string", file=sys.stderr)
            return 1

    path = registry_path(project)
    if path.exists() and not args.force:
        print(
            f"error: {path} already exists (pass --force to overwrite)",
            file=sys.stderr,
        )
        return 1

    data = {
        "schema_version": SCHEMA_VERSION,
        "environment_id": args.env_id.strip(),
        "group": {
            "id": args.group_id.strip(),
            "name": args.group_name.strip(),
        },
        "roles": {role: None for role in ROLES},
        "reports": {},
    }
    save_registry(project, data)
    print(path)

    in_git, is_tracked, is_ignored = git_status(project)
    if in_git and (is_tracked or not is_ignored):
        print(
            "warning: .rstack/threads.yaml is inside a git repo and not git-ignored; "
            "add .rstack/ or .rstack/threads.yaml to .gitignore",
            file=sys.stderr,
        )
    return 0


def cmd_set_role(args: argparse.Namespace) -> int:
    project = Path(args.project).resolve()
    if args.role not in ROLES:
        print(
            f"error: invalid role {args.role!r}; expected one of: {', '.join(ROLES)}",
            file=sys.stderr,
        )
        return 1
    if not _is_nonempty_str(args.thread_id):
        print("error: thread-id must be a non-empty string", file=sys.stderr)
        return 1

    try:
        data = load_registry(project)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    tid = args.thread_id.strip()
    data["roles"][args.role] = None if tid == "null" else tid
    save_registry(project, data)
    print(f"{args.role}: {data['roles'][args.role] or 'null'}")
    return 0


def cmd_set_report(args: argparse.Namespace) -> int:
    project = Path(args.project).resolve()
    if not _is_nonempty_str(args.slug):
        print("error: report slug must be a non-empty string", file=sys.stderr)
        return 1
    if not _is_nonempty_str(args.thread_id):
        print("error: thread-id must be a non-empty string", file=sys.stderr)
        return 1

    try:
        data = load_registry(project)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    slug = args.slug.strip()
    tid = args.thread_id.strip()
    data["reports"][slug] = tid
    save_registry(project, data)
    print(f"reports.{slug}: {tid}")
    return 0


def cmd_get(args: argparse.Namespace) -> int:
    project = Path(args.project).resolve()
    try:
        data = load_registry(project)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    key = args.key.strip()
    if key in data["roles"]:
        val = data["roles"][key]
        print("null" if val is None else val)
        return 0
    if key in data["reports"]:
        print(data["reports"][key])
        return 0

    print(f"error: unknown role or report {key!r}", file=sys.stderr)
    return 1


def cmd_route(args: argparse.Namespace) -> int:
    """Print `<role> <thread id|null>` for a playbook; null means hub must lazy-spawn the role."""
    name = args.playbook.strip().lower()
    role = next((r for r, names in PLAYBOOK_OWNER.items() if name in names), None)
    if role is None:
        print(f"error: unknown playbook {args.playbook!r}", file=sys.stderr)
        return 1
    try:
        val = load_registry(Path(args.project).resolve())["roles"][role]
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(role, "null" if val is None else val)
    return 0


def cmd_show(args: argparse.Namespace) -> int:
    project = Path(args.project).resolve()
    try:
        data = load_registry(project)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    path = registry_path(project)
    print(f"Registry: {path}")
    print(f"Schema: {data['schema_version']}")
    print(f"Environment: {data['environment_id']}")
    print(f"Group: {data['group']['name']} ({data['group']['id']})")
    print("Roles:")
    for role in ROLES:
        val = data["roles"].get(role)
        print(f"  {role}: {val if val is not None else 'null'}")
    print("Reports:")
    if data["reports"]:
        for slug, tid in data["reports"].items():
            print(f"  {slug}: {tid}")
    else:
        print("  (none)")
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    project = Path(args.project).resolve()
    try:
        load_registry(project)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    in_git, is_tracked, is_ignored = git_status(project)
    if in_git:
        if is_tracked:
            print(
                f"error: {REGISTRY_REL} is tracked by git; untrack it (`git rm --cached {REGISTRY_REL}`) and ignore it in .gitignore",
                file=sys.stderr,
            )
            return 1
        if not is_ignored:
            print(
                f"error: {REGISTRY_REL} is NOT git-ignored; add `.rstack/` or `{REGISTRY_REL}` to .gitignore",
                file=sys.stderr,
            )
            return 1
        print(f"ok: {registry_path(project)} (schema valid, git-ignored)")
        return 0

    print(f"ok: {registry_path(project)} (schema valid, not in a git repo)")
    return 0


def selftest() -> int:
    """Exercise init, set-role, set-report, get, and check in a temporary directory."""
    def _quiet(argv: list[str]) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = main(argv)
        return rc, out.getvalue(), err.getvalue()

    with tempfile.TemporaryDirectory() as td:
        proj = Path(td) / "demo-proj"
        proj.mkdir()

        # 1. init (non-git temp dir)
        rc, out, err = _quiet([
            "init", "--project", str(proj),
            "--env-id", "env-test",
            "--group-id", "11111111-2222-3333-4444-555555555555",
            "--group-name", "Demo Group",
        ])
        assert rc == 0, f"init failed: {err}"
        data = load_registry(proj)
        assert list(data["roles"].keys()) == list(ROLES), data["roles"]
        assert all(v is None for v in data["roles"].values()), data["roles"]
        assert data["reports"] == {}, data["reports"]

        # 2. check outside git repo passes
        rc, out, err = _quiet(["check", "--project", str(proj)])
        assert rc == 0 and "not in a git repo" in out, (rc, out, err)

        # 3. set-role (valid, clear with null, invalid)
        for role, tid in (
            ("hub", "thr-hub"),
            ("lab_docs", "thr-docs"),
            ("lab_analysis", "thr-ana"),
            ("writing", "thr-write"),
            ("playbook_control", "thr-pc"),
        ):
            rc, out, err = _quiet(["set-role", "--project", str(proj), role, tid])
            assert rc == 0, f"set-role {role} failed: {err}"
            rc_g, out_g, _ = _quiet(["get", "--project", str(proj), role])
            assert rc_g == 0 and out_g.strip() == tid, (rc_g, out_g)

        rc, out, err = _quiet(["set-role", "--project", str(proj), "playbook_control", "null"])
        assert rc == 0 and "null" in out, (rc, out, err)
        assert load_registry(proj)["roles"]["playbook_control"] is None

        rc, _, err = _quiet(["set-role", "--project", str(proj), "bad_role", "thr-x"])
        assert rc == 1 and "invalid role" in err, (rc, err)

        # 4. set-report + get
        rc, out, err = _quiet(["set-report", "--project", str(proj), "solid-electrolyte", "thr-rep-1"])
        assert rc == 0 and "reports.solid-electrolyte: thr-rep-1" in out, (rc, out, err)
        rc_g, out_g, _ = _quiet(["get", "--project", str(proj), "solid-electrolyte"])
        assert rc_g == 0 and out_g.strip() == "thr-rep-1", (rc_g, out_g)

        # 5. check inside git repo (ignored vs unignored vs tracked)
        if shutil.which("git"):
            subprocess.run(["git", "-C", str(proj), "init", "-q"], check=True)
            subprocess.run(["git", "-C", str(proj), "config", "user.email", "test@example.com"], check=True)
            subprocess.run(["git", "-C", str(proj), "config", "user.name", "Test"], check=True)

            rc, _, err = _quiet(["check", "--project", str(proj)])
            assert rc == 1 and "NOT git-ignored" in err, (rc, err)

            (proj / ".gitignore").write_text(".rstack/\n", encoding="utf-8")
            rc, out, err = _quiet(["check", "--project", str(proj)])
            assert rc == 0 and "git-ignored" in out, (rc, out, err)

            subprocess.run(["git", "-C", str(proj), "add", "-f", ".rstack/threads.yaml"], check=True)
            rc, _, err = _quiet(["check", "--project", str(proj)])
            assert rc == 1 and "tracked by git" in err, (rc, err)

            subprocess.run(["git", "-C", str(proj), "rm", "-q", "--cached", ".rstack/threads.yaml"], check=True)
            rc, out, err = _quiet(["check", "--project", str(proj)])
            assert rc == 0 and "git-ignored" in out, (rc, out, err)

    assert [r for r, n in PLAYBOOK_OWNER.items() if "raw intake" in n] == ["lab_docs"]
    assert sum(len(n) for n in PLAYBOOK_OWNER.values()) == len({x for n in PLAYBOOK_OWNER.values() for x in n})
    print("selftest ok")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Manage a project's local git-ignored T3 thread registry (.rstack/threads.yaml)."
    )
    parser.add_argument(
        "--selftest",
        action="store_true",
        help="Run built-in self-tests inside a temporary directory",
    )
    sub = parser.add_subparsers(dest="command")

    p_init = sub.add_parser("init", help="Initialize .rstack/threads.yaml")
    p_init.add_argument("--project", required=True, help="Project directory")
    p_init.add_argument("--env-id", required=True, help="T3 environment ID")
    p_init.add_argument("--group-id", required=True, help="T3 thread group UUID")
    p_init.add_argument("--group-name", required=True, help="T3 thread group name")
    p_init.add_argument(
        "--force", action="store_true", help="Overwrite an existing threads.yaml"
    )
    p_init.set_defaults(func=cmd_init)

    p_role = sub.add_parser("set-role", help="Set a mission-thread role ID")
    p_role.add_argument("--project", required=True, help="Project directory")
    p_role.add_argument("role", help=f"Role name ({', '.join(ROLES)})")
    p_role.add_argument("thread_id", help="T3 thread ID (or 'null' to clear)")
    p_role.set_defaults(func=cmd_set_role)

    p_rep = sub.add_parser("set-report", help="Set a report-specific thread ID")
    p_rep.add_argument("--project", required=True, help="Project directory")
    p_rep.add_argument("slug", help="Report folder slug")
    p_rep.add_argument("thread_id", help="T3 thread ID")
    p_rep.set_defaults(func=cmd_set_report)

    p_get = sub.add_parser("get", help="Get thread ID for a role or report slug")
    p_get.add_argument("--project", required=True, help="Project directory")
    p_get.add_argument("key", help="Role name or report slug")
    p_get.set_defaults(func=cmd_get)

    p_route = sub.add_parser("route", help="Which mission thread owns a playbook")
    p_route.add_argument("--project", required=True, help="Project directory")
    p_route.add_argument("playbook", help="Playbook name, e.g. 'raw intake'")
    p_route.set_defaults(func=cmd_route)

    p_show = sub.add_parser("show", help="Show the thread registry")
    p_show.add_argument("--project", required=True, help="Project directory")
    p_show.set_defaults(func=cmd_show)

    p_check = sub.add_parser(
        "check", help="Validate threads.yaml schema and git-ignore status"
    )
    p_check.add_argument("--project", required=True, help="Project directory")
    p_check.set_defaults(func=cmd_check)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.selftest:
        return selftest()
    if not args.command:
        parser.error("the following arguments are required: command")
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
