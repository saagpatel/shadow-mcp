"""Server identity: how shadow-mcp decides two sightings are the same server.

The hard part of discovery is that one logical server appears under different
names and command shapes across hosts:

    ~/.claude.json   personal-ops -> /Users/dev/.claude/bin/personal-ops-mcp
    ~/.codex          personal_ops -> /Users/dev/.codex/bin/personal-ops-mcp
    a running process              -> node .../mcp-server.js (no clean name)

We derive a stable *signature* from the command/url and a *normalized name*,
then the inventory layer unions sightings that share either one.
"""

from __future__ import annotations

import os
import re
import shlex

from .models import ServerSpec
from .redact import _REDACTED

# Tools that *run a package* — the meaningful identity is the package, not the runner.
PACKAGE_RUNNERS = {"npx", "bunx", "uvx", "pnpm", "yarn", "dlx"}
# Interpreters/launchers — identity is the module (-m) or the script.
LAUNCHERS = {"python", "python3", "uv", "uvx", "poetry", "pipx", "node", "bun", "deno"}
# Shell shims to see through to the real first argument.
SHIMS = {"sh", "bash", "zsh", "env", "exec"}
# File extensions that mark a path as an interpreted script. A script's identity
# is its *path*, not its bare basename: two different project-local `server.js`
# servers are different servers, so any path ending in one of these is qualified
# by its parent directory. Structural-by-extension rather than an enumerated name
# list, so a script name nobody anticipated (`worker.js`, `handler.py`) is still
# disambiguated and can never silently false-merge.
SCRIPT_EXTS = (".js", ".mjs", ".cjs", ".ts", ".mts", ".py", ".rb", ".php", ".pl", ".sh")


# A word after an option we do not know may be that option's value, and so a secret. The
# package or script then stays open: it is not named, and such servers are not merged by it.
OPEN = "(not shown)"
_PACKAGE_OPTIONS = {"--from", "--package"}
_VALUE_OPTIONS = set(
    "--with --with-editable --with-requirements --python --index --default-index --index-url "
    "--extra-index-url --registry --cache-dir --env-file --workspace --cwd --dir -C -W -X".split()
)
_SWITCHES = set(
    "-y --yes -q --quiet -s --silent --no-install --prefer-offline --prefer-online --offline "
    "--isolated --refresh --no-cache -n --no-config --native-tls --system-certs -v --verbose -U "
    "--upgrade --bun --lfs --frozen --locked --no-sync -u -B -E -I -S -O -A --allow-all".split()
)
# `docker run`: the image tells two servers apart, not the word "docker".
_CONTAINER_TOOLS = {"docker", "podman"}
_RUN_VALUES = set(
    "-e --env --env-file -v --volume --mount -p --publish --name --network --net -w --workdir "
    "-u --user --entrypoint --platform --pull -l --label -m --memory --cpus --add-host -h "
    "--hostname --restart --cap-add --cap-drop --security-opt --tmpfs --gpus --dns".split()
)
_RUN_SWITCHES = set(
    "-i -t -it -ti -d --rm --init --interactive --tty --detach --privileged --read-only -P".split()
)
_SHELL_OPTIONS = set("-c -lc -ic -l -i -e -x --login --noprofile --norc".split())
_SHELL_SYNTAX = re.compile(r"[;&|<>`\n]|\$\(")


def normalize_name(name: str) -> str:
    """Fold name variants together: 'personal_ops' / 'Personal-Ops' -> 'personal-ops'."""
    return name.strip().lower().replace("_", "-").replace(" ", "-")


# Suffixes a resolved binary/process name carries that its config name omits,
# e.g. the running `github-mcp-server` is the configured `github`.
_RELAX_SUFFIXES = ("-mcp-server", "-mcp-srv", "-mcp", "-server")


def relaxed_name(name: str) -> str:
    """Strip trailing -mcp/-server decorations so a process can match its config twin."""
    n = normalize_name(name)
    changed = True
    while changed:
        changed = False
        for suf in _RELAX_SUFFIXES:
            if n.endswith(suf) and len(n) > len(suf):
                n = n[: -len(suf)]
                changed = True
    return n


def normalize_url(url: str) -> str:
    """Strip scheme + trailing slash, lowercase host/path for stable comparison."""
    u = url.strip().lower()
    for scheme in ("https://", "http://", "sse://", "ws://", "wss://"):
        if u.startswith(scheme):
            u = u[len(scheme) :]
            break
    return u.rstrip("/")


def _strip_version(pkg: str) -> str:
    """'@scope/pkg@1.2.3' -> '@scope/pkg'; 'pkg@latest' -> 'pkg'."""
    if pkg.startswith("@"):
        # scoped: keep the leading @, only split a version after the package name
        at = pkg.find("@", 1)
        return pkg[:at] if at != -1 else pkg
    return pkg.split("@", 1)[0]


def _script_token(path: str) -> str:
    """Identity token for a command/script path.

    A path that points at a script file is qualified by its parent directory, so
    two different project-local ``server.js`` servers never collide on the bare
    basename; the same server seen across hosts at the same path still matches,
    and distinctively-named cross-host installs still merge via the inventory's
    name union. A non-script executable keeps its (distinctive) basename.
    """
    p = path.strip().lower()
    base = os.path.basename(p)
    if base.endswith(SCRIPT_EXTS):
        parent = os.path.basename(os.path.dirname(p))
        if parent and parent != ".":
            return f"{parent}/{base}"
    return base


def _first_non_flag(args: list[str]) -> str | None:
    for a in args:
        if a and not a.startswith("-"):
            return a
    return None


def _first_word(args: list[str], *, package: bool) -> str | None:
    """The package (or script) in ``args``, ``OPEN`` if it cannot be told from a value."""
    skip = {"exec", "dlx", "run", "tool"} if package else set()
    option = ""  # the option right before this word, unless it takes no value
    for a in args:
        if a.startswith("-"):
            option = "" if "=" in a or a in _SWITCHES else a
            continue
        previous, option = option, ""
        if not a or a in skip or a == _REDACTED or previous in _VALUE_OPTIONS:
            continue
        if package and (not previous or previous in _PACKAGE_OPTIONS):
            return a
        if not package and (
            not previous
            or previous in {"--directory", "--project"}
            or a.lower().endswith(SCRIPT_EXTS)
        ):
            return a
        return OPEN
    return None


def _package_token(pkg: str) -> str:
    """A package without version. A package URL loses its login, query and fragment."""
    if "://" in pkg:
        return re.split(r"[?#]", re.sub(r"//[^/]*@", "//", pkg), maxsplit=1)[0].lower()
    pkg = _strip_version(pkg)
    return os.path.basename(pkg).lower() if "/" in pkg and not pkg.startswith("@") else pkg.lower()


def _image(args: list[str]) -> str:
    """The image of ``docker run ARGS`` without tag, ``OPEN`` if it is not certain."""
    if args[:1] == ["container"]:
        args = args[1:]
    if args[:1] != ["run"]:
        return OPEN
    words = iter(args[1:])
    for a in words:
        if a in _RUN_VALUES:
            next(words, None)
        elif a == _REDACTED:
            return OPEN  # hidden because of the word before it, such as --name=token-server
        elif not a.startswith("-"):
            return re.sub(r":[^/:]*$", "", a.split("@", 1)[0]).lower() or OPEN
        elif "=" not in a and a not in _RUN_SWITCHES:
            return OPEN
    return OPEN


def _shell_words(text: str) -> list[str] | None:
    """The words of a simple ``sh -c`` command, None if it is more than one command."""
    if _SHELL_SYNTAX.search(text):
        return None
    try:
        words = shlex.split(text)
    except ValueError:
        return None
    while words and "=" in words[0]:
        words = words[1:]
    return words or None


def _module_after_m(args: list[str]) -> str | None:
    for i, a in enumerate(args):
        if a.lower().endswith(SCRIPT_EXTS):
            return None  # `app.py -m VALUE`: the option belongs to the script
        if a == "-m" and i + 1 < len(args):
            return args[i + 1]
    return None


def stdio_reference(spec: ServerSpec) -> str:
    """Reduce a stdio command+args to its stable identity token."""
    cmd = (spec.command or "").strip()
    args = list(spec.args)
    if re.search(r"\s-", cmd):  # a whole command line in `command`
        words = _shell_words(cmd)
        if words is None:
            return OPEN
        cmd, args = words[0], words[1:] + args
    base = os.path.basename(cmd).lower()
    # The path a generic-script token is derived from; advances past a shim so we
    # disambiguate by the *real* script's dir, not the shell's ("sh").
    ref = cmd

    # See through a shell shim: `sh -c "real ..."` or `env FOO=bar real ...`
    if base in SHIMS:
        shim = base
        nxt = _first_non_flag([a for a in args if "=" not in a or " " in a])
        if nxt and any(c.isspace() for c in nxt):
            words = _shell_words(nxt)
            if words is None:
                return f"{shim} {OPEN}"
            ref, args = words[0], words[1:]
            base = os.path.basename(ref).lower()
            if base in SHIMS:
                return f"{shim} {OPEN}"
        elif nxt:
            option = args[args.index(nxt) - 1] if args.index(nxt) else ""
            if option.startswith("-") and "=" not in option and option not in _SHELL_OPTIONS:
                return f"{shim} {OPEN}"
            base = os.path.basename(nxt).lower()
            args = args[args.index(nxt) + 1 :] if nxt in args else args
            ref = nxt

    if base in PACKAGE_RUNNERS:
        short = "--python" if base == "uvx" else "--package"
        pkg = _first_word([short if a == "-p" else a for a in args], package=True)
        if pkg and pkg != OPEN:
            return _package_token(pkg)
        if args:
            return f"{base} {OPEN}"

    if base in _CONTAINER_TOOLS and args:
        image = _image(args)
        return f"{base} {OPEN}" if image == OPEN else image

    if base in LAUNCHERS:
        mod = None if base in {"node", "bun", "deno"} else _module_after_m(args)
        if mod:
            return mod.lower()
        script = _first_word([a for a in args if a not in PACKAGE_RUNNERS], package=False)
        if script == OPEN:
            return f"{base} {OPEN}"
        if script:
            return _script_token(script)

    if base:
        # the reference may itself be a script path; _script_token qualifies a
        # script by its dir and leaves a distinctive binary basename untouched.
        return _script_token(ref)
    script = _first_word(args, package=False)
    return _script_token(script) if script and script != OPEN else "unknown"


def signature(spec: ServerSpec) -> str:
    """A stable cross-source key for one server."""
    if spec.url:
        return "url:" + normalize_url(spec.url)
    return "cmd:" + stdio_reference(spec)
