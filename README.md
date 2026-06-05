# ahk2espanso Converter

A small, dependency-free Python converter for the **portable subset** of AutoHotkey v2 hotstrings to Espanso match YAML.

## What it converts

Supported first:

- `::trigger::replacement`
- `:options:trigger::replacement`
- Common AHK replacement tokens:
  - `{Enter}` / `{Return}` → newline
  - `{Tab}` → tab
  - `{Space}` → space
- Common AHK backtick escapes:
  - `` `n `` → newline
  - `` `t `` → tab
  - `` `: `` → literal colon
  - `` `` `` → literal backtick

## What it reports instead of faking

The converter deliberately warns on features that are not native Espanso match behavior:

- AHK hotkeys, such as `^!t::`
- `Send`, `Run`, mouse, and window automation blocks
- `WinActivate`, `ControlSend`, `DllCall`, `ComObject`, registry access, and similar Windows-specific features
- AHK `X` executing hotstrings

## Run

```bash
python3 ahk2espanso.py examples/sample.ahk -o converted_output
```

Generated files:

```text
converted_output/
  espanso/
    match/
      ahk_converted.yml
  reports/
    conversion_report.md
```

## Install into Espanso

Copy the generated YAML file into your Espanso match directory, usually:

```text
$CONFIG/match/
```

Then reload Espanso and test each converted match.

## Example

Input:

```ahk
::brb::be right back
::sig::Best regards,{Enter}Jeramee
```

Generated Espanso YAML:

```yaml
matches:
  - trigger: ":brb"
    replace: "be right back"
    word: true
    propagate_case: true
    label: "Converted from AHK line 1"
  - trigger: ":sig"
    replace: |
      Best regards,
      Jeramee
    word: true
    propagate_case: true
    label: "Converted from AHK line 2"
```

## Test

```bash
python3 -m unittest discover -s tests -v
```
