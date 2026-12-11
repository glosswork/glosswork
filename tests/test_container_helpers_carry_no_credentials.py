"""``container_tests/`` commits no credential-shaped literal.

The container tests used to carry a default admin password and a 32-character bootstrap
secret as string literals. They are fixtures, but they look exactly like what a secret
scanner is built to find, and once the repository is public every one of them is a finding
nobody can tell from a real leak. They are generated per run now
(``container_tests/docker_support.py``: ``fresh_secret``, ``fresh_password``).

This walks the syntax tree rather than grepping, so a docstring that names a password does
not count and a literal split across a call does. Two shapes are refused: a string of eight
characters or more assigned to, or passed as, a name that says it is a secret, and any
string that looks like a generated credential whatever it is called (twenty or more
characters with no space, mixing upper case, lower case and a digit). The second is what a
renamed constant would still trip.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
CONTAINER_TESTS = REPO_ROOT / "container_tests"

SECRET_NAME = re.compile(r"secret|password|passwd|token|credential", re.IGNORECASE)
CREDENTIAL_SHAPE = re.compile(r"^[A-Za-z0-9_\-!@#%^&*+=.]{20,}$")


def _is_str(node: ast.AST | None) -> bool:
    return isinstance(node, ast.Constant) and isinstance(node.value, str)


def _named_literals(tree: ast.AST) -> list[tuple[int, str, str]]:
    """``(line, name, value)`` for each string literal bound to a secret-sounding name."""
    found: list[tuple[int, str, str]] = []

    def add(name: str, value: ast.AST | None, line: int) -> None:
        if (
            SECRET_NAME.search(name)
            and isinstance(value, ast.Constant)
            and isinstance(value.value, str)
            and len(value.value) >= 8
            and value.value.startswith(("http://", "https://")) is False
        ):
            found.append((line, name, value.value))

    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    add(target.id, node.value, node.lineno)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            add(node.target.id, node.value, node.lineno)
        elif isinstance(node, ast.keyword) and node.arg:
            add(node.arg, node.value, node.value.lineno)
        elif isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values, strict=True):
                if isinstance(key, ast.Constant) and isinstance(key.value, str):
                    add(key.value, value, value.lineno)
        elif isinstance(node, ast.arguments):
            positional = [*node.posonlyargs, *node.args]
            defaults = [None] * (len(positional) - len(node.defaults)) + list(node.defaults)
            for arg, default in zip(positional, defaults, strict=True):
                add(arg.arg, default, arg.lineno)
            for arg, default in zip(node.kwonlyargs, node.kw_defaults, strict=True):
                add(arg.arg, default, arg.lineno)
    return found


def _shaped_literals(tree: ast.AST) -> list[tuple[int, str]]:
    found: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            value = node.value
            if (
                CREDENTIAL_SHAPE.match(value)
                and re.search(r"[A-Z]", value)
                and re.search(r"[a-z]", value)
                and re.search(r"[0-9]", value)
            ):
                found.append((node.lineno, value))
    return found


def _offenders(source: str, filename: str) -> list[str]:
    tree = ast.parse(source)
    named = [f"{filename}:{line} {name} = {value!r}" for line, name, value in _named_literals(tree)]
    shaped = [f"{filename}:{line} {value!r}" for line, value in _shaped_literals(tree)]
    return named + shaped


def test_no_container_test_file_commits_a_credential_shaped_literal() -> None:
    files = sorted(CONTAINER_TESTS.glob("*.py"))
    assert files, "container_tests/ holds no Python files; the path moved"
    offenders: list[str] = []
    for path in files:
        offenders += _offenders(path.read_text(), path.name)
    assert offenders == [], (
        "a credential-shaped literal is committed under container_tests/; generate it with "
        f"docker_support.fresh_secret() or fresh_password() instead: {offenders}"
    )


def test_the_detector_sees_the_literals_it_exists_to_refuse() -> None:
    """Fails if the rule stops finding the old shapes, or starts refusing ordinary text."""
    old_password = 'def bootstrap_admin(password: str = "ContainerTest1234!"): ...'
    assert _offenders(old_password, "x.py")
    # The retired fixture, assembled here so this file commits no such literal itself.
    retired = "n6QHcLmR2vTkX8pZ" + "wFdJbY4sA7eG3uNq"
    old_secret = f'SECRET = "{retired}"'
    assert len(_offenders(old_secret, "x.py")) == 2  # by name, and by shape
    renamed = f'VALUE = "{retired}"'
    assert _offenders(renamed, "x.py")
    lowercase_named = 'OPERATOR_TOKEN = "operator-token-for-container-tst"'
    assert _offenders(lowercase_named, "x.py")
    ordinary = (
        '"""A docstring about the password policy."""\n'
        'SUBSCRIBE_URL = "https://example.com/subscribe?token=abc"\n'
        'EVENT = "embedding_jobs_reclaimed"\n'
        'prefix = "gw_pat_"\n'
        "secret = generate()\n"
    )
    assert _offenders(ordinary, "x.py") == []
