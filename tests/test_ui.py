import os
import unittest


@unittest.skipUnless(os.getenv("ENERGY_SIM_UI_TEST") == "1", "UI integration is opt-in")
class UITests(unittest.TestCase):
    def test_run_and_sensitivity(self):
        from streamlit.testing.v1 import AppTest

        app = AppTest.from_file("app.py", default_timeout=60).run()
        self.assertFalse(app.exception)
        self.assertFalse(app.error)
        buttons = {button.label: button for button in app.button}
        buttons["年間シミュレーションを実行"].click().run()
        self.assertFalse(app.exception)
        self.assertEqual(len(app.metric), 4)
        buttons = {button.label: button for button in app.button}
        buttons["感度分析を実行"].click().run()
        self.assertFalse(app.exception)
        self.assertFalse(app.error)
