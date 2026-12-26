"""A value next to an option we do not know may be a secret: it must not become a server's identity."""

from __future__ import annotations

import json

import pytest

from shadow_mcp.cli import main
from shadow_mcp.collectors._common import infer_spec, parse_mcp_servers_block
from shadow_mcp.identity import signature
from shadow_mcp.inventory import build_inventory

S = "zq-made-up-9xk"


def _sig(command: str, *args: str) -> str:
    return signature(infer_spec({"command": command, "args": list(args)}))


@pytest.mark.parametrize(
    ("command", "args", "expected"),
    [
        ("npx", ["--unknown", S, "-y", "pkg@1.0"], "cmd:npx (not shown)"),
        ("npx", ["-t", S, "-y", "pkg"], "cmd:npx (not shown)"),
        ("uvx", ["--unknown", S, "pkg==1.0"], "cmd:uvx (not shown)"),
        ("node", ["--unknown", S, "/x/app/server.js"], "cmd:node (not shown)"),
        ("bash", ["-c", f"tool --unknown {S}"], "cmd:tool"),
        ("bash", ["-c", f"cd /x && tool {S}"], "cmd:bash (not shown)"),
        (
            "npx",
            ["-y", f"git+https://{S}@example.invalid/r.git"],
            "cmd:git+https://example.invalid/r.git",
        ),
        (
            "npx",
            ["-y", f"https://u:{S}@example.invalid/p.tgz?x={S}"],
            "cmd:https://example.invalid/p.tgz",
        ),
        ("docker", ["run", "--unknown", S, "img/a"], "cmd:docker (not shown)"),
        ("docker", ["run", "-i", "--rm", "-e", f"X={S}", "ghcr.io/o/a:1.2"], "cmd:ghcr.io/o/a"),
        ("docker", ["run", f"--env=X={S}", "localhost:5000/a"], "cmd:localhost:5000/a"),
        ("docker", ["exec", "-i", "box", "tool"], "cmd:docker (not shown)"),
        # Known options keep the package and the script.
        ("npx", ["--token", S, "-y", "pkg@1.0"], "cmd:pkg"),
        ("npx", ["-y", "--quiet", "@scope/pkg@1.0"], "cmd:@scope/pkg"),
        ("npx", ["--package", "@scope/pkg", "tool"], "cmd:@scope/pkg"),
        ("uvx", ["--python", "3.12", "--from", "pkg", "tool"], "cmd:pkg"),
        ("node", ["--inspect", "/x/app/server.js"], "cmd:app/server.js"),
        ("sh", ["-c", "npx -y pkg"], "cmd:pkg"),
    ],
)
def test_identity_never_holds_a_possible_secret(
    command: str, args: list[str], expected: str
) -> None:
    assert _sig(command, *args) == expected


@pytest.mark.parametrize(
    "args",
    [
        ["-c", f"npx -y pkg --api-key {S}"],
        ["-c", f"npx -y pkg --api-key={S}"],
        ["-c", f"npx -y pkg --api-key '{S} more'"],
        ["-c", f"cd /x && MY_TOKEN={S} pkg"],
        ["--header", f"X-API-Key: {S}"],
        ["--header", f"Authorization: Basic {S}"],
        [f"--header=Authorization: Basic {S}"],
        [f"--header=X-API-Key: {S}"],
        [f"-H X-API-Key: {S}"],
        [f"https://{S}@example.invalid/mcp"],
    ],
)
def test_known_secrets_inside_one_argument_are_redacted(args: list[str]) -> None:
    text = " ".join(infer_spec({"command": "sh", "args": args}).args)
    assert S not in text and "REDACTED" in text


def test_ordinary_arguments_stay_as_they_are() -> None:
    args = [
        "-y",
        "pkg",
        "ssh://git@example.invalid/r",
        "--url",
        "https://h.invalid:8080/a?m=x@y",
        "a b",
    ]
    assert infer_spec({"command": "npx", "args": args}).args == args


@pytest.mark.parametrize("option", ["--token", "--unknown"])
def test_two_servers_are_not_merged_because_a_value_is_hidden(option: str) -> None:
    block = {n: {"command": "npx", "args": [option, f"{S}{n}", f"pkg-{n}"]} for n in ("a", "b")}
    found = parse_mcp_servers_block(
        block, source="claude_code", location="/x/.claude.json", scope="user"
    )
    assert len(build_inventory(found)) == 2


def test_two_docker_servers_stay_two_and_the_same_image_merges() -> None:
    def found(images: dict[str, str]) -> int:
        block = {
            n: {"command": "docker", "args": ["run", "-i", "--rm", i]} for n, i in images.items()
        }
        servers = parse_mcp_servers_block(
            block, source="claude_code", location="/x/.claude.json", scope="user"
        )
        return len(build_inventory(servers))

    assert found({"one": "img/a", "two": "img/b"}) == 2
    assert found({"one": "img/a:1", "two": "img/a:2"}) == 1


def test_json_report_shows_an_unknown_value_only_in_args(
    tmp_path, capsys: pytest.CaptureFixture[str]
) -> None:  # type: ignore[no-untyped-def]
    server = {"command": "npx", "args": ["--unknown", S, "-y", "pkg"]}
    (tmp_path / ".claude.json").write_text(json.dumps({"mcpServers": {"made-up": server}}))
    main(["scan", "--format", "json", "--no-processes", "--no-cli", "--home", str(tmp_path)])
    entry = json.loads(capsys.readouterr().out)["servers"][0]
    assert S in entry["entry"]["spec"].pop("args")
    assert S not in json.dumps(entry)
