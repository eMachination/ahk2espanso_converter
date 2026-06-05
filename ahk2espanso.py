#!/usr/bin/env python3
"""
ahk2espanso.py

One-way converter for the portable subset of AutoHotkey v2 hotstrings to
Espanso match YAML.

Supported first-class conversion:
  - Auto-replace hotstrings: ::trigger::replacement
  - Optioned hotstrings: :options:trigger::replacement
  - Common AHK Send replacement tokens such as {Enter}, {Tab}, {Space}
  - AHK backtick escapes such as `n, `t, `:, ``

Reported, not silently converted:
  - AHK hotkeys such as ^!t:: ...
  - context-sensitive directives such as #HotIf / HotIfWin...
  - Windows-only or automation-heavy commands: WinActivate, ControlSend,
    DllCall, ComObject, RegRead, Click, MouseMove, etc.

No external Python packages are required.
"""

from __future__ import annotations

import argparse
import dataclasses
import datetime as _dt
import json
import re
import sys
from pathlib import Path
from typing import Iterable, Literal

Severity = Literal["info", "warning", "unsupported", "error"]


@dataclasses.dataclass(frozen=True)
class ConversionWarning:
    line_no: int
    severity: Severity
    code: str
    message: str
    source: str


@dataclasses.dataclass(frozen=True)
class EspansoMatch:
    source_line: int
    trigger: str
    replace: str
    label: str | None = None
    word: bool | None = None
    propagate_case: bool | None = None
    force_mode: str | None = None


@dataclasses.dataclass(frozen=True)
class ConvertResult:
    matches: list[EspansoMatch]
    warnings: list[ConversionWarning]
    ignored_lines: int


UNSUPPORTED_PATTERNS: tuple[tuple[str, re.Pattern[str], str], ...] = (
    (
        "CONTEXT_SENSITIVE_DIRECTIVE",
        re.compile(r"^\s*#(?:HotIf|HotIfWinActive|HotIfWinExist|IfWinActive|IfWinExist)\b", re.I),
        "Context-sensitive AHK conditions do not map directly to Espanso match YAML.",
    ),
    (
        "WINDOW_CONTROL",
        re.compile(r"\b(?:WinActivate|WinMove|WinWait|WinWaitActive|WinClose|WinGet|WinSet)\b", re.I),
        "AHK window-control commands are desktop-automation features, not native Espanso matches.",
    ),
    (
        "CONTROL_COMMAND",
        re.compile(r"\b(?:ControlSend|ControlClick|ControlFocus|ControlGet|ControlSetText)\b", re.I),
        "AHK Control* commands rely on the Windows control model and require a manual Linux rewrite.",
    ),
    (
        "WIN32_API",
        re.compile(r"\b(?:DllCall|ComObject|RegRead|RegWrite|RegDelete|PostMessage|SendMessage)\b", re.I),
        "Windows API, COM, registry, or message calls cannot be translated to Espanso YAML.",
    ),
    (
        "MOUSE_AUTOMATION",
        re.compile(r"\b(?:Click|MouseMove|MouseClick|MouseClickDrag|MouseGetPos)\b", re.I),
        "Mouse automation is not native Espanso match behavior.",
    ),
    (
        "RUN_COMMAND",
        re.compile(r"\bRun\b", re.I),
        "Program launching may need Espanso shell variables or a manual Linux command mapping.",
    ),
    (
        "SEND_COMMAND",
        re.compile(r"\b(?:Send|SendText|SendInput|SendEvent|SendPlay)\b", re.I),
        "Send commands outside auto-replace hotstrings are not converted by default.",
    ),
)

HOTKEY_LINE = re.compile(
    r"^\s*(?:[~*$<>^!+#&A-Za-z0-9_\-\[\]{};:'\",./\\]+)::",
    re.ASCII,
)

# Common key tokens found in AHK hotstring replacement text, which follows Send
# syntax unless option T/text mode is used.
SEND_TOKEN_MAP = {
    "enter": "\n",
    "return": "\n",
    "numpadenter": "\n",
    "tab": "\t",
    "space": " ",
    "esc": "",
    "escape": "",
}

UNSUPPORTED_SEND_TOKENS = {
    "backspace",
    "bs",
    "delete",
    "del",
    "left",
    "right",
    "up",
    "down",
    "home",
    "end",
    "pgup",
    "pgdn",
    "ctrl",
    "alt",
    "shift",
    "lctrl",
    "rctrl",
    "lalt",
    "ralt",
    "lshift",
    "rshift",
    "lwin",
    "rwin",
}

AHK_OPTION_NOTES = {
    "*": "AHK '*' expands without an ending character. Espanso may need regular trigger behavior review.",
    "?": "AHK '?' permits inside-word expansion. Espanso may need word/left_word/right_word review.",
    "b0": "AHK B0 keeps the typed abbreviation. Espanso normally replaces the trigger.",
    "c": "AHK C is case-sensitive. Espanso matching/case behavior should be reviewed.",
    "c1": "AHK C1 controls conformance/case behavior. Espanso case behavior should be reviewed.",
    "o": "AHK O omits the ending character. Espanso behavior should be reviewed manually.",
    "r": "AHK R sends raw replacement text. Converter treats replacement mostly as literal text.",
    "t": "AHK T uses text mode. Converter treats replacement mostly as literal text.",
    "x": "AHK X executes code instead of auto-replacing text. This is unsupported for Espanso YAML.",
}


def normalize_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def strip_bom(text: str) -> str:
    return text.lstrip("\ufeff")


def strip_inline_comment_for_non_hotstring(line: str) -> str:
    """Remove simple AHK comments from non-hotstring lines.

    AHK comments are nuanced; this intentionally handles only safe cases:
    a semicolon at the start or after whitespace outside obvious quoted strings.
    Hotstring replacement lines are not passed through this function because
    semicolons may be replacement text.
    """
    in_double = False
    escaped = False
    for i, ch in enumerate(line):
        if escaped:
            escaped = False
            continue
        if ch == "`":
            escaped = True
            continue
        if ch == '"':
            in_double = not in_double
            continue
        if ch == ";" and not in_double and (i == 0 or line[i - 1].isspace()):
            return line[:i].rstrip()
    return line.rstrip()


def decode_ahk_backtick_escapes(text: str) -> str:
    """Decode the common AHK escape character sequences."""
    out: list[str] = []
    i = 0
    while i < len(text):
        ch = text[i]
        if ch != "`" or i == len(text) - 1:
            out.append(ch)
            i += 1
            continue
        nxt = text[i + 1]
        mapping = {
            "n": "\n",
            "r": "\r",
            "t": "\t",
            "b": "\b",
            "v": "\v",
            "a": "\a",
            "f": "\f",
            "`": "`",
            ";": ";",
            ":": ":",
            ",": ",",
            "%": "%",
        }
        out.append(mapping.get(nxt.lower(), nxt))
        i += 2
    return "".join(out)


def parse_hotstring(line: str, line_no: int) -> tuple[str, str, str] | None:
    """Parse common AHK v2 auto-replace hotstring syntax.

    Returns (options, trigger, replacement) or None.
    Supported shape:
      :options:trigger::replacement
      ::trigger::replacement
    """
    if not line.startswith(":"):
        return None

    # Find the option-closing colon. In ::abc::def, this is index 1.
    opt_end = line.find(":", 1)
    if opt_end == -1:
        return None

    options = line[1:opt_end]
    rest = line[opt_end + 1 :]
    sep = rest.find("::")
    if sep == -1:
        return None

    trigger = rest[:sep]
    replacement = rest[sep + 2 :]

    if not trigger:
        return None

    return options, trigger, replacement


def split_hotstring_options(options: str) -> list[str]:
    """Return a normalized list of hotstring option tokens.

    AHK options may be single flags (* ? C O R T X) or option+number forms
    (B0, C1, Kn, Pn, SIn, Z). This is intentionally conservative.
    """
    raw = options.strip()
    if not raw:
        return []

    tokens: list[str] = []
    i = 0
    while i < len(raw):
        ch = raw[i]
        if ch.isspace():
            i += 1
            continue
        lower = ch.lower()
        if lower in {"b", "c", "k", "p", "s", "z"}:
            j = i + 1
            while j < len(raw) and (raw[j].isdigit() or raw[j].isalpha() and lower == "s"):
                j += 1
            tokens.append(raw[i:j].lower())
            i = j
        else:
            tokens.append(ch.lower())
            i += 1
    return tokens


def convert_send_tokens(text: str, warnings: list[ConversionWarning], line_no: int, source: str) -> str:
    """Convert common AHK Send replacement tokens to literal Espanso text."""

    def repl(match: re.Match[str]) -> str:
        token_text = match.group(1).strip()
        token_key = token_text.lower()

        # AHK permits repetition like {Enter 2}; handle simple repeated Enter/Tab/Space.
        base = token_key
        count = 1
        parts = token_key.split()
        if len(parts) == 2 and parts[1].isdigit():
            base = parts[0]
            count = max(0, int(parts[1]))

        if base in SEND_TOKEN_MAP:
            return SEND_TOKEN_MAP[base] * count

        if base in UNSUPPORTED_SEND_TOKENS or base.startswith(("ctrl", "alt", "shift", "win")):
            warnings.append(
                ConversionWarning(
                    line_no=line_no,
                    severity="warning",
                    code="UNSUPPORTED_SEND_TOKEN",
                    message=f"Replacement token {{{token_text}}} is key automation, not plain Espanso text; it was omitted.",
                    source=source,
                )
            )
            return ""

        # Literal brace escaping cases used in AHK Send syntax.
        if token_text == "{}":
            return "{}"
        if token_text == "{":
            return "{"
        if token_text == "}":
            return "}"

        warnings.append(
            ConversionWarning(
                line_no=line_no,
                severity="warning",
                code="UNKNOWN_SEND_TOKEN",
                message=f"Replacement token {{{token_text}}} was kept as literal text; review manually.",
                source=source,
            )
        )
        return "{" + token_text + "}"

    return re.sub(r"\{([^{}]+)\}", repl, text)


def convert_replacement_text(raw: str, options: list[str], warnings: list[ConversionWarning], line_no: int, source: str) -> str:
    text = decode_ahk_backtick_escapes(raw)
    # Raw/text options make AHK less likely to interpret Send tokens. Keep braces literal
    # in those cases except for common newline escapes already handled above.
    if "r" in options or "t" in options:
        return text
    return convert_send_tokens(text, warnings, line_no, source)


def espanso_trigger(trigger: str, prefix: str) -> str:
    decoded = decode_ahk_backtick_escapes(trigger)
    if prefix and not decoded.startswith(prefix):
        return prefix + decoded
    return decoded


def infer_espanso_options(options: list[str], warnings: list[ConversionWarning], line_no: int, source: str) -> tuple[bool | None, bool | None]:
    """Infer limited Espanso match options from AHK hotstring options.

    Returns (word, propagate_case). Uncertain semantics are reported.
    """
    option_set = set(options)
    word: bool | None = None
    propagate_case: bool | None = None

    # Default AHK hotstrings generally require an ending character. Espanso's
    # word:true best approximates standalone word expansion for many abbreviation
    # use cases. If the user supplied ? or *, do not force word:true.
    if "?" not in option_set and "*" not in option_set:
        word = True

    # Espanso can preserve trigger casing with propagate_case. This approximates
    # common AHK hotstring case behavior, but C/C1 variants deserve review.
    if not any(o.startswith("c") for o in option_set):
        propagate_case = True

    for opt in options:
        note = AHK_OPTION_NOTES.get(opt)
        if note:
            severity: Severity = "unsupported" if opt == "x" else "warning"
            warnings.append(
                ConversionWarning(
                    line_no=line_no,
                    severity=severity,
                    code="AHK_HOTSTRING_OPTION_REVIEW",
                    message=f"Option {opt!r}: {note}",
                    source=source,
                )
            )

    return word, propagate_case


def classify_non_hotstring(line: str, line_no: int) -> ConversionWarning | None:
    clean = strip_inline_comment_for_non_hotstring(line).strip()
    if not clean:
        return None
    if clean.startswith("#Requires"):
        return ConversionWarning(line_no, "info", "IGNORED_DIRECTIVE", "Ignored AHK #Requires directive.", line)
    if clean.startswith("#"):
        for code, pattern, message in UNSUPPORTED_PATTERNS:
            if pattern.search(clean):
                return ConversionWarning(line_no, "unsupported", code, message, line)
        return ConversionWarning(line_no, "warning", "UNRECOGNIZED_DIRECTIVE", "AHK directive was not converted.", line)

    # Check unsupported/script commands before generic hotkey detection.
    for code, pattern, message in UNSUPPORTED_PATTERNS:
        if pattern.search(clean):
            return ConversionWarning(line_no, "unsupported" if code != "RUN_COMMAND" and code != "SEND_COMMAND" else "warning", code, message, line)

    if HOTKEY_LINE.match(clean):
        return ConversionWarning(line_no, "unsupported", "AHK_HOTKEY", "AHK hotkeys are not native Espanso matches; only hotstrings are converted by default.", line)

    if re.match(r"^\s*[A-Za-z_][\w]*\s*:=", clean):
        return ConversionWarning(line_no, "warning", "AHK_ASSIGNMENT", "AHK variable assignment was not converted.", line)

    return ConversionWarning(line_no, "warning", "UNRECOGNIZED_LINE", "Line was not converted.", line)


def convert_ahk_to_espanso(text: str, trigger_prefix: str = ":") -> ConvertResult:
    text = strip_bom(normalize_newlines(text))
    matches: list[EspansoMatch] = []
    warnings: list[ConversionWarning] = []
    ignored_lines = 0

    for line_no, raw_line in enumerate(text.split("\n"), start=1):
        # Preserve hotstring replacement text exactly after the separator, but strip
        # trailing newline already removed by split().
        line = raw_line.rstrip("\n")
        if not line.strip():
            ignored_lines += 1
            continue
        if line.lstrip().startswith(";"):
            ignored_lines += 1
            continue

        candidate = line.strip()
        parsed = parse_hotstring(candidate, line_no)
        if parsed is not None:
            options_raw, trigger_raw, replacement_raw = parsed
            options = split_hotstring_options(options_raw)
            if "x" in options:
                warnings.append(
                    ConversionWarning(
                        line_no=line_no,
                        severity="unsupported",
                        code="EXECUTING_HOTSTRING",
                        message="AHK X hotstrings execute code and cannot be represented as static Espanso replacements.",
                        source=line,
                    )
                )
                continue

            trigger = espanso_trigger(trigger_raw, trigger_prefix)
            replacement = convert_replacement_text(replacement_raw, options, warnings, line_no, line)
            word, propagate_case = infer_espanso_options(options, warnings, line_no, line)
            label = f"Converted from AHK line {line_no}"
            matches.append(
                EspansoMatch(
                    source_line=line_no,
                    trigger=trigger,
                    replace=replacement,
                    label=label,
                    word=word,
                    propagate_case=propagate_case,
                )
            )
            continue

        warning = classify_non_hotstring(line, line_no)
        if warning:
            warnings.append(warning)

    return ConvertResult(matches=matches, warnings=warnings, ignored_lines=ignored_lines)


def yaml_quote(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def yaml_multiline(value: str, indent: int = 4) -> str:
    pad = " " * indent
    if value == "":
        return '""'
    if "\n" not in value:
        return yaml_quote(value)
    lines = value.split("\n")
    return "|\n" + "\n".join(pad + line for line in lines)


def render_espanso_yaml(matches: Iterable[EspansoMatch]) -> str:
    out: list[str] = []
    out.append("# Generated by ahk2espanso.py")
    out.append("# Review conversion_report.md before installing.")
    out.append("matches:")
    count = 0
    for item in matches:
        count += 1
        out.append(f"  - trigger: {yaml_quote(item.trigger)}")
        out.append(f"    replace: {yaml_multiline(item.replace, indent=6)}")
        if item.word is not None:
            out.append(f"    word: {str(item.word).lower()}")
        if item.propagate_case is not None:
            out.append(f"    propagate_case: {str(item.propagate_case).lower()}")
        if item.label:
            out.append(f"    label: {yaml_quote(item.label)}")
    if count == 0:
        out.append("  # No convertible AHK hotstrings were found.")
    out.append("")
    return "\n".join(out)


def render_report(result: ConvertResult, input_path: Path | None = None) -> str:
    now = _dt.datetime.now().isoformat(timespec="seconds")
    out: list[str] = []
    out.append("# ahk2espanso Conversion Report")
    out.append("")
    out.append(f"Generated: `{now}`")
    if input_path:
        out.append(f"Input: `{input_path}`")
    out.append("")
    out.append("## Summary")
    out.append("")
    out.append(f"- Converted Espanso matches: **{len(result.matches)}**")
    out.append(f"- Ignored blank/comment lines: **{result.ignored_lines}**")
    out.append(f"- Report entries: **{len(result.warnings)}**")
    out.append("")
    out.append("## Converted matches")
    out.append("")
    if result.matches:
        for match in result.matches:
            preview = match.replace.replace("\n", "\\n")
            if len(preview) > 100:
                preview = preview[:97] + "..."
            out.append(f"- Line {match.source_line}: `{match.trigger}` → `{preview}`")
    else:
        out.append("No auto-replace hotstrings were converted.")
    out.append("")
    out.append("## Warnings and unsupported lines")
    out.append("")
    if result.warnings:
        for warning in result.warnings:
            src = warning.source.strip().replace("`", "\\`")
            out.append(f"### Line {warning.line_no}: {warning.severity.upper()} / {warning.code}")
            out.append("")
            out.append(warning.message)
            out.append("")
            out.append(f"Source: `{src}`")
            out.append("")
    else:
        out.append("No warnings.")
        out.append("")
    out.append("## Install note")
    out.append("")
    out.append("Copy the generated YAML file into your Espanso `$CONFIG/match/` directory, then reload Espanso.")
    out.append("Keep this report next to the generated file until you have tested the converted snippets.")
    out.append("")
    return "\n".join(out)


def write_outputs(result: ConvertResult, output_dir: Path, output_name: str, input_path: Path | None) -> tuple[Path, Path]:
    match_dir = output_dir / "espanso" / "match"
    report_dir = output_dir / "reports"
    match_dir.mkdir(parents=True, exist_ok=True)
    report_dir.mkdir(parents=True, exist_ok=True)

    yaml_path = match_dir / output_name
    report_path = report_dir / "conversion_report.md"
    yaml_path.write_text(render_espanso_yaml(result.matches), encoding="utf-8")
    report_path.write_text(render_report(result, input_path=input_path), encoding="utf-8")
    return yaml_path, report_path


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Convert the portable AHK v2 hotstring subset to Espanso match YAML.",
    )
    parser.add_argument("input", type=Path, help="Path to an AutoHotkey v2 .ahk file.")
    parser.add_argument("-o", "--output-dir", type=Path, default=Path("ahk2espanso_out"), help="Output directory. Default: ahk2espanso_out")
    parser.add_argument("--output-name", default="ahk_converted.yml", help="Generated Espanso YAML filename. Default: ahk_converted.yml")
    parser.add_argument("--trigger-prefix", default=":", help="Prefix added to Espanso triggers when not already present. Default: ':'")
    parser.add_argument("--no-trigger-prefix", action="store_true", help="Do not add a prefix to Espanso triggers.")
    parser.add_argument("--stdout", action="store_true", help="Print generated YAML to stdout instead of writing files.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    if not args.input.exists():
        parser.error(f"Input file does not exist: {args.input}")

    prefix = "" if args.no_trigger_prefix else args.trigger_prefix
    source = args.input.read_text(encoding="utf-8-sig")
    result = convert_ahk_to_espanso(source, trigger_prefix=prefix)

    if args.stdout:
        sys.stdout.write(render_espanso_yaml(result.matches))
        if result.warnings:
            sys.stderr.write(f"\n{len(result.warnings)} report entries generated. Run without --stdout for conversion_report.md.\n")
        return 0

    yaml_path, report_path = write_outputs(result, args.output_dir, args.output_name, args.input)
    print(f"Generated Espanso YAML: {yaml_path}")
    print(f"Generated report:       {report_path}")
    print(f"Converted matches:      {len(result.matches)}")
    print(f"Report entries:         {len(result.warnings)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
