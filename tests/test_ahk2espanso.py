import unittest

from ahk2espanso import convert_ahk_to_espanso, render_espanso_yaml


class Ahk2EspansoTests(unittest.TestCase):
    def test_simple_hotstring(self):
        result = convert_ahk_to_espanso("::brb::be right back\n")
        self.assertEqual(len(result.matches), 1)
        self.assertEqual(result.matches[0].trigger, ":brb")
        self.assertEqual(result.matches[0].replace, "be right back")

    def test_enter_token(self):
        result = convert_ahk_to_espanso("::sig::Best regards,{Enter}Jeramee\n")
        self.assertEqual(result.matches[0].replace, "Best regards,\nJeramee")
        rendered = render_espanso_yaml(result.matches)
        self.assertIn("replace: |", rendered)
        self.assertIn("Best regards,", rendered)

    def test_backtick_escapes(self):
        result = convert_ahk_to_espanso("::x::hello`nworld `: ok `` done\n")
        self.assertEqual(result.matches[0].replace, "hello\nworld : ok ` done")

    def test_x_hotstring_is_unsupported(self):
        result = convert_ahk_to_espanso(":X:go::SomeFunction()\n")
        self.assertEqual(len(result.matches), 0)
        self.assertTrue(any(w.code == "EXECUTING_HOTSTRING" for w in result.warnings))

    def test_hotkey_is_reported(self):
        result = convert_ahk_to_espanso('^!t::SendText "Hello"\n')
        self.assertEqual(len(result.matches), 0)
        self.assertTrue(any(w.code in {"AHK_HOTKEY", "SEND_COMMAND"} for w in result.warnings))

    def test_no_prefix_mode(self):
        result = convert_ahk_to_espanso("::brb::be right back\n", trigger_prefix="")
        self.assertEqual(result.matches[0].trigger, "brb")


if __name__ == "__main__":
    unittest.main()
