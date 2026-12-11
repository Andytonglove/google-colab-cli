# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

import re

_SECRET_FIELD_PATTERN = r"(?:[\w-]*token|code|code_verifier|client_secret|[\w-]*(?:(?:api|access|signing)[_-]?key|password|private[_-]?key))"
# Each alternative has exactly one capturing group, the prefix to keep:
# redact_text keeps m.group(m.lastindex) and masks the rest.
# Grouped value repeats are possessive (++) so long values use constant memory.
_SECRET_RE = re.compile(
    rf"""
    # Credential header in a dict, tuple, bytes or raw line; keeps the scheme.
    (\b(?:authorization|cookie|set-cookie|x-colab-runtime-proxy-token
        |x-goog-colab-token)(?:['"]?\s*:|['"]\s*,)\s*(?:b?['"])?
        (?:(?:bearer|basic)\s+)?)[^'"\r\n]+
    # Quoted token key in JSON or a dict repr, also bytes or escaped JSON; the
    # value runs through JSON escapes like \/ up to a quote, escaped or not.
    |((?<![\w-])b?\\?['"]{_SECRET_FIELD_PATTERN}\\?['"]\s*:\s*b?\\?['"])
        (?:[^'"\\]|\\[^'"])++
    # Token key in a URL query or form body, also percent- or JSON-escaped
    # (%3D, %253D, \u003d), at a word start or after %XX, %25XX or \uXXXX.
    |((?:(?<![\w-])|(?<=%[0-9a-f]{{2}})|(?<=%25[0-9a-f]{{2}})
        |(?<=\\u[0-9a-f]{{4}}))
        {_SECRET_FIELD_PATTERN}(?:=|%(?:25)?3D|\\u003d))
        (?:[^&\s'"#%]|%(?!(?:25)?26)[0-9a-f]{{2}})++
    # Bearer or Basic credential anywhere in free text.
    |(\b(?:bearer|basic)\s+)[\w.~+/=-]{{8,}}
    """,
    re.IGNORECASE | re.VERBOSE,
)


_TOKEN_PREFIX = re.compile(
    r"\b(?:hf_|github_pat_|gh[pousr]_|sk-|ya29\.)[A-Za-z0-9_.-]{8,}"
)
_URL_PASSWORD = re.compile(r"(https?://[^/\s:@]+:)[^/\s@]+@", re.I)


def redact_text(text: str, *, source: bool = False) -> str:
    def mask(match: re.Match) -> str:
        prefix = match.group(match.lastindex)
        if (
            source
            and prefix.lower() == "code="
            and text[match.start() - 1 : match.start()] not in {"?", "&"}
        ):
            return match.group()
        return prefix + "REDACTED"

    text = _SECRET_RE.sub(mask, text)
    text = _URL_PASSWORD.sub(r"\1REDACTED@", text)
    return _TOKEN_PREFIX.sub("REDACTED", text)
