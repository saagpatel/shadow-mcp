"""Scrub inline secrets out of command args and URLs.

Config collectors only ever keep env var *names*, but process and CLI sightings
carry raw command lines and URLs that can embed a secret (``--api-key XYZ``,
``https://h/mcp?token=XYZ``, ``https://user:pass@h``). A security tool must not
leak a secret into its own inventory, so every ServerSpec runs its args and url
through these before storage.
"""

from __future__ import annotations

import re

_SECRET = re.compile(
    r"(?i)(token|secret|password|passwd|credential|api[-_]?key|access[-_]?key|"
    r"auth[-_]?token|\bkey\b)"
)
_URL_QUERY_SECRET = re.compile(
    r"(?i)([?&](?:token|secret|password|auth|apikey|api[-_]?key|access[-_]?token|key)[^=]*=)[^&\s]*"
)
_URL_USERINFO = re.compile(r"(//[^/@\s]+:)[^/@\s]+@")
_URL_PASSWORD_WITH_AT = re.compile(r"(//[^/@:?#\s]*:)[^/?#\s]*@")
# A login without a colon is often a token: https://TOKEN@host. "git@" is a fixed name.
_URL_USER_ONLY = re.compile(r"//(?!git@)[^/@:?#\s]+@")

# A secret inside one argument: `sh -c "tool --api-key XYZ"` or a header such as
# `X-API-Key: XYZ`. A header value ends at the closing quote, everything else at a space.
_NAME = (
    r"[\w.-]{0,80}(?:authorization|token|secret|password|passwd|credential|api[-_]?key|"
    r"access[-_]?key)[\w.-]{0,80}"
)
_INLINE_HEADER = re.compile(rf"(?i)((?:^|[\s\"'=]){_NAME}\s*:\s*)[^\"'\n]+")
_INLINE_OPTION = re.compile(
    rf"(?i)((?:^|[\s\"'])(?:-{{1,2}}{_NAME}(?:\s+|=)|{_NAME}=))(?:\"[^\"]*\"|'[^']*'|[^\s\"']+)"
)

# `--header=X-Auth-Token:Bearer XYZ`, split by ps: the scheme alone is not the secret yet.
_SCHEME_ONLY = re.compile(r"(?i):\s*(?:bearer|basic|token)$")

# Known credential SHAPES — caught regardless of the surrounding flag name, so a
# bearer token / provider key in a command line is redacted even when its flag
# (e.g. --header) is not in our secret vocabulary. Specific prefixes keep the
# false-positive rate near zero.
_SECRET_VALUE = re.compile(
    r"(?i)(?:bearer\s+[A-Za-z0-9._\-]+"
    r"|sk-[A-Za-z0-9_\-]{12,}"
    r"|gh[posru]_[A-Za-z0-9]{16,}"
    r"|xox[abposr]-[A-Za-z0-9-]{8,}"
    r"|eyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]+"
    r"|AKIA[0-9A-Z]{12,})"
)

_REDACTED = "REDACTED"


def scrub_value_shapes(text: str) -> str:
    """Redact any known credential shape embedded anywhere in a token/string."""
    return _SECRET_VALUE.sub(_REDACTED, text)


def _scrub_inline(text: str) -> str:
    text = _INLINE_HEADER.sub(rf"\1{_REDACTED}", text)
    if any(c.isspace() for c in text):
        text = _INLINE_OPTION.sub(rf"\1{_REDACTED}", text)
    return text


def scrub_args(args: list[str]) -> list[str]:
    out: list[str] = []
    redact_next = False
    for a in args:
        if redact_next:
            out.append(_REDACTED)
            redact_next = False
            continue
        if "=" in a:
            key, _, value = a.partition("=")
            if value and _SECRET.search(key.lstrip("-")):
                out.append(f"{_scrub_inline(key)}={_REDACTED}")
                continue
        given = a
        # URLs can contain userinfo and query credentials, so use the URL
        # scrubber before the general credential-shape backstop.
        if "://" in a:
            a = scrub_url(a)
        a = _scrub_inline(a)
        a = scrub_value_shapes(a)
        out.append(a)
        # The secret is the following token: `--api-key XYZ`, or `--header=X-API-Key: XYZ`
        # split at the space by ps. Not if this token held the value itself.
        redact_next = (
            (a == given or bool(_SCHEME_ONLY.search(given)))
            and _REDACTED not in given
            and a.startswith("-")
            and bool(_SECRET.search(a))
        )
    return out


def scrub_url(url: str) -> str:
    url = _URL_USERINFO.sub(rf"\1{_REDACTED}@", url)
    url = _URL_PASSWORD_WITH_AT.sub(rf"\1{_REDACTED}@", url)
    url = _URL_USER_ONLY.sub(f"//{_REDACTED}@", url)
    url = _URL_QUERY_SECRET.sub(rf"\1{_REDACTED}", url)
    return scrub_value_shapes(url)
