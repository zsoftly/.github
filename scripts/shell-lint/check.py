"""Check changed shell files without executing code from the checked-out repository."""

import argparse
import os
import re
import stat
import subprocess
import sys
from pathlib import Path


class CheckError(RuntimeError):
    """Raised when the repository state cannot be checked safely."""


COMMIT_SHA = re.compile(r"[0-9a-f]{40,64}\Z")


def run(command: list[str]) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(command, capture_output=True, check=False, text=False)


def git_output(
    repository: Path, arguments: list[str], *, literal_pathspecs: bool = False
) -> bytes:
    command = ["git", "-C", str(repository)]
    if literal_pathspecs:
        command.append("--literal-pathspecs")
    result = run([*command, *arguments])
    if result.returncode:
        stderr = result.stderr.decode(errors="replace").strip()
        raise CheckError(f"git {' '.join(arguments)} failed: {stderr}")
    return result.stdout


def changed_shell_files(repository: Path, base: str, head: str) -> list[Path]:
    """Return changed, tracked, regular .sh and .bash files in a Git range."""
    if not COMMIT_SHA.fullmatch(base) or not COMMIT_SHA.fullmatch(head):
        raise CheckError("base and head must be commit SHAs")
    checked_out_head = git_output(repository, ["rev-parse", "HEAD"]).decode().strip()
    if checked_out_head != head:
        raise CheckError("repository HEAD does not match the requested head")
    output = git_output(
        repository,
        [
            "diff",
            "--no-ext-diff",
            "--no-textconv",
            "--merge-base",
            "--name-only",
            "-z",
            "--diff-filter=ACMRT",
            base,
            head,
            "--",
            "*.sh",
            "*.bash",
        ],
    )
    files = []
    for raw_path in output.split(b"\0"):
        if not raw_path:
            continue
        relative_path = os.fsdecode(raw_path)
        if Path(relative_path).is_absolute() or ".." in Path(relative_path).parts:
            raise CheckError(f"invalid repository path: {relative_path!r}")
        index_entry = git_output(
            repository,
            ["ls-files", "--stage", "-z", "--", relative_path],
            literal_pathspecs=True,
        )
        entries = [entry for entry in index_entry.split(b"\0") if entry]
        if len(entries) != 1 or not entries[0].startswith((b"100644 ", b"100755 ")):
            raise CheckError(f"{relative_path!r} is not a tracked regular file")
        path = repository / relative_path
        try:
            file_status = path.lstat()
        except FileNotFoundError as error:
            raise CheckError(f"{relative_path!r} disappeared after Git diff") from error
        if not stat.S_ISREG(file_status.st_mode):
            raise CheckError(f"{relative_path!r} is not a regular file")
        files.append(path)
    return files


def run_checks(files: list[Path], shellcheck: str, shfmt: str) -> bool:
    """Run the linters against paths only. The files are never sourced or executed."""
    failed = False
    for path in files:
        for command in (
            [shellcheck, "--norc", "--", str(path)],
            [shfmt, "-d", "--", str(path)],
        ):
            result = run(command)
            if result.returncode:
                failed = True
                sys.stdout.buffer.write(result.stdout)
                sys.stderr.buffer.write(result.stderr)
    return not failed


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repository", type=Path)
    parser.add_argument("base")
    parser.add_argument("head")
    parser.add_argument("--shellcheck", default="shellcheck")
    parser.add_argument("--shfmt", default="shfmt")
    arguments = parser.parse_args(argv)

    try:
        files = changed_shell_files(
            arguments.repository, arguments.base, arguments.head
        )
    except CheckError as error:
        print(f"shell lint check failed safely: {error}", file=sys.stderr)
        return 2
    if not files:
        print("No changed shell files to check.")
        return 0
    print("Checking changed shell files:")
    for path in files:
        print(path)
    return 0 if run_checks(files, arguments.shellcheck, arguments.shfmt) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
