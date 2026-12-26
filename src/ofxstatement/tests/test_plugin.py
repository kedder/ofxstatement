import unittest
from unittest import mock


from importlib.metadata import EntryPoint, EntryPoints

from ofxstatement import plugin


class PluginTest(unittest.TestCase):
    def test_get_plugin(self) -> None:
        class SamplePlugin(plugin.Plugin):
            def get_parser(self):
                return mock.Mock()

        ep = mock.Mock()
        ep.load.return_value = SamplePlugin
        ep_patch = mock.patch(
            "ofxstatement.plugin.entry_points", return_value=EntryPoints([ep])
        )
        with ep_patch:
            p = plugin.get_plugin("sample", mock.Mock("UI"), mock.Mock("Settings"))
            self.assertIsInstance(p, SamplePlugin)

    def test_get_plugin_conflict(self) -> None:
        ep = mock.Mock()

        ep_patch = mock.patch(
            "ofxstatement.plugin.entry_points", return_value=EntryPoints([ep, ep])
        )
        with ep_patch:
            with self.assertRaises(plugin.PluginNameConflict):
                plugin.get_plugin("conflicting", mock.Mock("UI"), mock.Mock("Settings"))

    def test_get_plugin_ignores_other_groups(self) -> None:
        # Other packages may have an entry point with the name of a plugin, for
        # example the "n26" command of the n26 package.
        eps = EntryPoints(
            [
                EntryPoint("sample", "ofxstatement.plugin:Plugin", "ofxstatement"),
                EntryPoint("sample", "other:main", "console_scripts"),
                EntryPoint("command", "other:main", "console_scripts"),
            ]
        )
        with mock.patch("ofxstatement.plugin.entry_points", eps.select):
            p = plugin.get_plugin("sample", mock.Mock("UI"), mock.Mock("Settings"))
            self.assertIsInstance(p, plugin.Plugin)

            with self.assertRaises(plugin.PluginNotRegistered):
                plugin.get_plugin("command", mock.Mock("UI"), mock.Mock("Settings"))

    def test_get_plugin_not_found(self) -> None:
        with self.assertRaises(plugin.PluginNotRegistered):
            plugin.get_plugin("not_existing", mock.Mock("UI"), mock.Mock("Settings"))

    def test_list_plugins_same_name(self) -> None:
        eps = EntryPoints(
            [
                EntryPoint("sample", "ofxstatement.plugin:Plugin", "ofxstatement"),
                EntryPoint("other", "ofxstatement.plugin:Plugin", "ofxstatement"),
                EntryPoint("sample", "ofxstatement.ui:UI", "ofxstatement"),
            ]
        )
        with mock.patch("ofxstatement.plugin.entry_points", eps.select):
            names = [name for name, _ in plugin.list_plugins()]
        self.assertEqual(names, ["other", "sample", "sample"])
