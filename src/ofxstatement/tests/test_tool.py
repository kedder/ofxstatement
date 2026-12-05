import os
import platform
import unittest
import tempfile
import io
import logging
import logging.handlers
import shutil
import decimal
from typing import Dict
from unittest import mock

from ofxstatement import tool, statement, configuration, parser, exceptions


class ToolTests(unittest.TestCase):
    def test_convert_configured(self) -> None:
        inputfname = os.path.join(self.tmpdir, "input")
        outputfname = os.path.join(self.tmpdir, "output")
        args = mock.Mock(type="test", input=inputfname, output=outputfname)

        config = {"test": {"plugin": "sample"}}

        parser = mock.Mock()
        parser.parse.return_value = statement.Statement()

        sample_plugin = mock.Mock()
        sample_plugin.get_parser.return_value = parser

        configpatch = mock.patch("ofxstatement.configuration.read", return_value=config)

        pluginpatch = mock.patch(
            "ofxstatement.plugin.get_plugin", return_value=sample_plugin
        )

        with configpatch, pluginpatch:
            ret = tool.convert(args)

        self.assertEqual(ret, 0)
        self.assertEqual(
            self.log.getvalue().splitlines(),
            ["INFO: Conversion completed: (0 lines, 0 invest-lines) %s" % inputfname],
        )

    def test_convert_noconf(self) -> None:
        inputfname = os.path.join(self.tmpdir, "input")
        outputfname = os.path.join(self.tmpdir, "output")
        args = mock.Mock(type="test", input=inputfname, output=outputfname)

        parser = mock.Mock()
        parser.parse.return_value = statement.Statement()

        sample_plugin = mock.Mock()
        sample_plugin.get_parser.return_value = parser

        noconfigpatch = mock.patch("ofxstatement.configuration.read", return_value=None)
        pluginpatch = mock.patch(
            "ofxstatement.plugin.get_plugin", return_value=sample_plugin
        )

        with noconfigpatch, pluginpatch:
            ret = tool.convert(args)

        self.assertEqual(ret, 0)

        self.assertEqual(
            self.log.getvalue().splitlines(),
            ["INFO: Conversion completed: (0 lines, 0 invest-lines) %s" % inputfname],
        )

    def test_convert_write_error_keeps_existing_output(self) -> None:
        inputfname = os.path.join(self.tmpdir, "input")
        outputfname = os.path.join(self.tmpdir, "output")
        with open(outputfname, "w") as f:
            f.write("previous output")
        args = mock.Mock(type="test", input=inputfname, output=outputfname)

        parser = mock.Mock()
        parser.parse.return_value = statement.Statement()

        sample_plugin = mock.Mock()
        sample_plugin.get_parser.return_value = parser

        noconfigpatch = mock.patch("ofxstatement.configuration.read", return_value=None)
        pluginpatch = mock.patch(
            "ofxstatement.plugin.get_plugin", return_value=sample_plugin
        )
        writerpatch = mock.patch(
            "ofxstatement.ofx.OfxWriter.toxml", side_effect=ValueError("bad value")
        )

        with noconfigpatch, pluginpatch, writerpatch:
            ret = tool.convert(args)

        self.assertEqual(ret, 1)
        with open(outputfname) as f:
            self.assertEqual(f.read(), "previous output")
        self.assertEqual(
            self.log.getvalue().splitlines(), ["ERROR: Cannot write OFX: bad value"]
        )

    def test_convert_encoding_error_keeps_existing_output(self) -> None:
        inputfname = os.path.join(self.tmpdir, "input")
        outputfname = os.path.join(self.tmpdir, "output")
        with open(outputfname, "w") as f:
            f.write("previous output")
        args = mock.Mock(type="test", input=inputfname, output=outputfname)

        stmt = statement.Statement("BID", "ACCID", "EUR")
        line = statement.StatementLine("1", None, "\u20bf memo", None)
        stmt.lines.append(line)
        parser = mock.Mock()
        parser.parse.return_value = stmt

        sample_plugin = mock.Mock()
        sample_plugin.get_parser.return_value = parser

        config = {"test": {"plugin": "sample", "encoding": "cp1252"}}
        configpatch = mock.patch("ofxstatement.configuration.read", return_value=config)
        pluginpatch = mock.patch(
            "ofxstatement.plugin.get_plugin", return_value=sample_plugin
        )

        with configpatch, pluginpatch:
            ret = tool.convert(args)

        self.assertEqual(ret, 1)
        with open(outputfname) as f:
            self.assertEqual(f.read(), "previous output")
        self.assertIn("ERROR: Cannot write OFX:", self.log.getvalue())

    def _convert_amount(self, amount: str, exact_amounts: bool) -> int:
        inputfname = os.path.join(self.tmpdir, "input")
        self.outputfname = os.path.join(self.tmpdir, "output")
        with open(self.outputfname, "w") as f:
            f.write("previous output")
        args = mock.Mock(
            type="test",
            input=inputfname,
            output=self.outputfname,
            pretty=False,
            exact_amounts=exact_amounts,
        )

        stmt = statement.Statement("BID", "ACCID", "EUR")
        stmt.lines.append(
            statement.StatementLine("1", None, "memo", decimal.Decimal(amount))
        )
        parser = mock.Mock()
        parser.parse.return_value = stmt

        sample_plugin = mock.Mock()
        sample_plugin.get_parser.return_value = parser

        noconfigpatch = mock.patch("ofxstatement.configuration.read", return_value=None)
        pluginpatch = mock.patch(
            "ofxstatement.plugin.get_plugin", return_value=sample_plugin
        )
        with noconfigpatch, pluginpatch:
            return tool.convert(args)

    def _output(self) -> str:
        with open(self.outputfname) as f:
            return f.read()

    def test_convert_exact_amounts(self) -> None:
        self.assertEqual(self._convert_amount("-1.005", exact_amounts=True), 0)
        self.assertIn("<TRNAMT>-1.005</TRNAMT>", self._output())

    def test_convert_rounds_by_default(self) -> None:
        self.assertEqual(self._convert_amount("-1.005", exact_amounts=False), 0)
        self.assertIn("<TRNAMT>-1.00</TRNAMT>", self._output())

    def test_convert_unwritable_exact_amount_keeps_output(self) -> None:
        self.assertEqual(self._convert_amount("1e-31", exact_amounts=True), 1)
        self.assertEqual(self._output(), "previous output")
        self.assertIn("TRNAMT", self.log.getvalue())

    def test_convert_without_exact_amounts_attribute_rounds(self) -> None:
        import argparse

        inputfname = os.path.join(self.tmpdir, "input")
        outputfname = os.path.join(self.tmpdir, "output")
        args = argparse.Namespace(
            type="test",
            input=inputfname,
            output=outputfname,
            pretty=False,
            config=None,
        )
        stmt = statement.Statement("BID", "ACCID", "EUR")
        stmt.lines.append(
            statement.StatementLine("1", None, "memo", decimal.Decimal("-1.005"))
        )
        parser = mock.Mock()
        parser.parse.return_value = stmt
        sample_plugin = mock.Mock()
        sample_plugin.get_parser.return_value = parser
        with (
            mock.patch("ofxstatement.configuration.read", return_value=None),
            mock.patch("ofxstatement.plugin.get_plugin", return_value=sample_plugin),
        ):
            self.assertEqual(tool.convert(args), 0)
        with open(outputfname) as f:
            self.assertIn("<TRNAMT>-1.00</TRNAMT>", f.read())

    def test_exact_amounts_flag_parses(self) -> None:
        parser = tool.make_args_parser()
        args = parser.parse_args(["convert", "-t", "x", "--exact-amounts", "i", "o"])
        self.assertTrue(args.exact_amounts)
        args = parser.parse_args(["convert", "-t", "x", "i", "o"])
        self.assertFalse(args.exact_amounts)

    def test_convert_to_stdout(self) -> None:
        args = mock.Mock(
            type="test", input=os.path.join(self.tmpdir, "input"), output="-"
        )
        parser = mock.Mock()
        parser.parse.return_value = statement.Statement()
        sample_plugin = mock.Mock()
        sample_plugin.get_parser.return_value = parser
        stdout = io.StringIO()
        with (
            mock.patch("ofxstatement.configuration.read", return_value=None),
            mock.patch("ofxstatement.plugin.get_plugin", return_value=sample_plugin),
            mock.patch("sys.stdout", stdout),
        ):
            ret = tool.convert(args)
        self.assertEqual(ret, 0)
        self.assertIn("<OFX>", stdout.getvalue())
        self.assertEqual(os.listdir(self.tmpdir), [])

    def test_convert_parseerror(self) -> None:
        inputfname = os.path.join(self.tmpdir, "input")
        outputfname = os.path.join(self.tmpdir, "output")

        class FailingParser(parser.StatementParser):
            def parse(self):
                raise exceptions.ParseError(23, "Catastrophic error")

        sample_plugin = mock.Mock()
        sample_plugin.get_parser.return_value = FailingParser()

        noconfigpatch = mock.patch("ofxstatement.configuration.read", return_value=None)

        pluginpatch = mock.patch(
            "ofxstatement.plugin.get_plugin", return_value=sample_plugin
        )

        with noconfigpatch, pluginpatch:
            ret = tool.run(["convert", "-t test", inputfname, outputfname])

        self.assertEqual(ret, 2)
        self.assertEqual(
            self.log.getvalue().splitlines(),
            ["ERROR: Parse error on line 23: Catastrophic error"],
        )

    def test_list_plugins_plugins(self) -> None:
        pl1 = mock.Mock(__doc__="Plugin one")
        pl2 = mock.Mock()
        plugins = [("pl1", pl1), ("pl2", pl2)]

        pluginpatch = mock.patch(
            "ofxstatement.plugin.list_plugins", return_value=plugins
        )
        outpatch = mock.patch("sys.stdout", self.log)

        with pluginpatch, outpatch:
            tool.run(["list-plugins"])

        self.assertEqual(
            self.log.getvalue().splitlines(),
            [
                "The following plugins are available: ",
                "",
                "  pl1              Plugin one",
                "  pl2              ",
            ],
        )

    def test_list_plugins_noplugins(self) -> None:
        pluginpatch = mock.patch("ofxstatement.plugin.list_plugins", return_value=[])
        outpatch = mock.patch("sys.stdout", self.log)
        with pluginpatch, outpatch:
            tool.run(["list-plugins"])

        self.assertEqual(
            self.log.getvalue().splitlines(),
            [
                "No plugins available. Install plugin eggs or create your own.",
                "See https://github.com/kedder/ofxstatement for more info.",
            ],
        )

    def test_editconfig_noconfdir(self) -> None:
        # config directory does not exist yet
        confdir = os.path.join(self.tmpdir, "config")
        confpath = os.path.join(confdir, "config.ini")
        locpatch = mock.patch.object(
            configuration, "get_default_location", return_value=confpath
        )

        call = mock.Mock()
        makedirs = mock.Mock()
        mkdirspatch = mock.patch("os.makedirs", makedirs)
        subprocesspatch = mock.patch("subprocess.call", call)
        envpatch = mock.patch("os.environ", {"EDITOR": "notepad.exe"})

        with locpatch, envpatch, mkdirspatch, subprocesspatch:
            tool.run(["edit-config"])

        makedirs.assert_called_once_with(confdir, mode=0o700)
        call.assert_called_once_with(["notepad.exe", confpath])

    def test_editconfig_existing(self) -> None:
        # config directory already exists
        confpath = os.path.join(self.tmpdir, "config.ini")
        locpatch = mock.patch.object(
            configuration, "get_default_location", return_value=confpath
        )
        makedirs = mock.Mock()
        mkdirspatch = mock.patch("os.makedirs", makedirs)

        call = mock.Mock()
        subprocesspatch = mock.patch("subprocess.call", call)

        env: Dict[str, str] = {}
        envpatch = mock.patch("os.environ", env)

        with locpatch, envpatch, mkdirspatch, subprocesspatch:
            tool.run(["edit-config"])

        self.assertEqual(makedirs.mock_calls, [])
        editors = {"Linux": "vim", "Darwin": "vi", "Windows": "notepad"}
        call.assert_called_once_with([editors[platform.system()], confpath])

    def setUp(self) -> None:
        self.tmpdir = tempfile.mkdtemp(suffix="ofxstatement")
        self.setUpLogging()

    def tearDown(self) -> None:
        self.tearDownLogging()
        shutil.rmtree(self.tmpdir)

    def setUpLogging(self) -> None:
        self.log = io.StringIO()
        fmt = logging.Formatter("%(levelname)s: %(message)s")
        self.loghandler = logging.StreamHandler(self.log)
        self.loghandler.setFormatter(fmt)
        logging.root.addHandler(self.loghandler)
        logging.root.setLevel(logging.INFO)

    def tearDownLogging(self) -> None:
        logging.root.removeHandler(self.loghandler)
