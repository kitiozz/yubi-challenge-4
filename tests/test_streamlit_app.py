import importlib.util
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "streamlit_app.py"


@unittest.skipUnless(
    importlib.util.find_spec("streamlit") is not None,
    "streamlit is not installed (python -m pip install -r requirements.txt)",
)
class StreamlitDemoTests(unittest.TestCase):
    def start(self):
        from streamlit.testing.v1 import AppTest

        return AppTest.from_file(str(APP), default_timeout=60).run()

    def paste_batch(self, text):
        at = self.start()
        at.radio[0].set_value("Paste JSONL").run()
        at.text_area[-1].set_value(text).run()
        at.button[1].click().run()
        return at

    def test_app_loads_without_errors(self):
        self.assertEqual([], list(self.start().exception))

    def test_empty_transcript_is_not_reported_as_clear(self):
        at = self.start()
        at.button[0].click().run()
        self.assertEqual([], [item.value for item in at.success])
        self.assertTrue(any("No calls could be audited" in item.value for item in at.error))

    def test_batch_of_only_malformed_rows_is_not_reported_as_clear(self):
        at = self.paste_batch("{bad json\n[1, 2, 3]")
        self.assertEqual([], [item.value for item in at.success])
        self.assertTrue(any("No calls could be audited" in item.value for item in at.error))

    def test_partly_malformed_batch_is_a_warning_not_a_success(self):
        at = self.paste_batch('{"call_id":"ok","transcript":"Agent: Hello"}\n{bad json')
        self.assertEqual([], [item.value for item in at.success])
        self.assertTrue(any("could not be audited" in item.value for item in at.warning))

    def test_clean_batch_still_shows_the_success_message(self):
        at = self.paste_batch('{"call_id":"ok","transcript":"Agent: Hello"}')
        self.assertTrue(any("No rule-based concerns" in item.value for item in at.success))

    def test_sample_batch_flags_the_unsafe_examples(self):
        at = self.start()
        at.button[1].click().run()
        self.assertEqual([], [item.value for item in at.success])
        self.assertTrue(at.warning)


if __name__ == "__main__":
    unittest.main()
