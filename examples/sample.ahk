#Requires AutoHotkey v2.0

; Simple text expansions
::brb::be right back
::sig::Best regards,{Enter}Jeramee
:*:oc1::You are Tier 1 OpenClaw. Inspect the repo and produce the next implementation slice.
:R:literal::Use literal braces like {this} and AHK escapes like `: and `n.

; These should be reported instead of silently converted
^!t::SendText "Hello from a hotkey"
^!e::Run "explorer.exe"
#HotIf WinActive("ahk_exe notepad.exe")
::runme::MsgBox "This is probably a scripted hotstring, not static replacement"
:X:doit::SomeFunction()
