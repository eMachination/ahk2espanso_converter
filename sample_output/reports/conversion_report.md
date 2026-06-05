# ahk2espanso Conversion Report

Generated: `2026-06-04T14:39:36`
Input: `examples/sample.ahk`

## Summary

- Converted Espanso matches: **5**
- Ignored blank/comment lines: **5**
- Report entries: **7**

## Converted matches

- Line 4: `:brb` → `be right back`
- Line 5: `:sig` → `Best regards,\nJeramee`
- Line 6: `:oc1` → `You are Tier 1 OpenClaw. Inspect the repo and produce the next implementation slice.`
- Line 7: `:literal` → `Use literal braces like {this} and AHK escapes like : and \n.`
- Line 13: `:runme` → `MsgBox "This is probably a scripted hotstring, not static replacement"`

## Warnings and unsupported lines

### Line 1: INFO / IGNORED_DIRECTIVE

Ignored AHK #Requires directive.

Source: `#Requires AutoHotkey v2.0`

### Line 6: WARNING / AHK_HOTSTRING_OPTION_REVIEW

Option '*': AHK '*' expands without an ending character. Espanso may need regular trigger behavior review.

Source: `:*:oc1::You are Tier 1 OpenClaw. Inspect the repo and produce the next implementation slice.`

### Line 7: WARNING / AHK_HOTSTRING_OPTION_REVIEW

Option 'r': AHK R sends raw replacement text. Converter treats replacement mostly as literal text.

Source: `:R:literal::Use literal braces like {this} and AHK escapes like \`: and \`n.`

### Line 10: WARNING / SEND_COMMAND

Send commands outside auto-replace hotstrings are not converted by default.

Source: `^!t::SendText "Hello from a hotkey"`

### Line 11: WARNING / RUN_COMMAND

Program launching may need Espanso shell variables or a manual Linux command mapping.

Source: `^!e::Run "explorer.exe"`

### Line 12: UNSUPPORTED / CONTEXT_SENSITIVE_DIRECTIVE

Context-sensitive AHK conditions do not map directly to Espanso match YAML.

Source: `#HotIf WinActive("ahk_exe notepad.exe")`

### Line 14: UNSUPPORTED / EXECUTING_HOTSTRING

AHK X hotstrings execute code and cannot be represented as static Espanso replacements.

Source: `:X:doit::SomeFunction()`

## Install note

Copy the generated YAML file into your Espanso `$CONFIG/match/` directory, then reload Espanso.
Keep this report next to the generated file until you have tested the converted snippets.
