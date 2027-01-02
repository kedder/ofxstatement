import argparse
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


def _convert_args(input: str, output: str, *options: str) -> argparse.Namespace:
    """Arguments as the command line gives them to convert()."""
    argv = ["convert", "-t", "test", *options, input, output]
    return tool.make_args_parser().parse_args(argv)


class ToolTests(unittest.TestCase):
    def test_convert_configured(self) -> None:
        inputfname = os.path.join(self.tmpdir, "input")
        outputfname = os.path.join(self.tmpdir, "output")
        args = _convert_args(inputfname, outputfname)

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
        args = _convert_args(inputfname, outputfname)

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

    def test_convert_preserves_input_when_output_is_same_file(self) -> None:
        inputfname = os.path.join(self.tmpdir, "input.csv")
        alias = os.path.join(self.tmpdir, "output.ofx")
        source = b"date,amount\n2026-01-01,2.50\n"
        with open(inputfname, "wb") as f:
            f.write(source)
        os.link(inputfname, alias)

        sample_plugin = mock.Mock()
        sample_plugin.get_parser.return_value.parse.return_value = statement.Statement()
        with (
            mock.patch("ofxstatement.configuration.read", return_value=None),
            mock.patch("ofxstatement.plugin.get_plugin", return_value=sample_plugin),
        ):
            for output in (inputfname, alias):
                with self.subTest(output=output):
                    ret = tool.convert(_convert_args(inputfname, output))
                    with open(inputfname, "rb") as f:
                        self.assertEqual(f.read(), source)
                    self.assertEqual(ret, 1)
        self.assertIn("Input and output refer to the same file", self.log.getvalue())

    def test_convert_write_error_keeps_existing_output(self) -> None:
        inputfname = os.path.join(self.tmpdir, "input")
        outputfname = os.path.join(self.tmpdir, "output")
        with open(outputfname, "w") as f:
            f.write("previous output")
        args = _convert_args(inputfname, outputfname)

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
        args = _convert_args(inputfname, outputfname)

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

    def _convert_amount(
        self, amount: str, *options: str, settings: Dict[str, str] | None = None
    ) -> int:
        inputfname = os.path.join(self.tmpdir, "input")
        self.outputfname = os.path.join(self.tmpdir, "output")
        with open(self.outputfname, "w") as f:
            f.write("previous output")
        args = _convert_args(inputfname, self.outputfname, *options)

        stmt = statement.Statement("BID", "ACCID", "EUR")
        stmt.lines.append(
            statement.StatementLine("1", None, "memo", decimal.Decimal(amount))
        )
        parser = mock.Mock()
        parser.parse.return_value = stmt

        sample_plugin = mock.Mock()
        sample_plugin.get_parser.return_value = parser

        config = None
        if settings is not None:
            config = {"test": {"plugin": "sample", **settings}}
        configpatch = mock.patch("ofxstatement.configuration.read", return_value=config)
        pluginpatch = mock.patch(
            "ofxstatement.plugin.get_plugin", return_value=sample_plugin
        )
        with configpatch, pluginpatch:
            return tool.convert(args)

    def _output(self) -> str:
        with open(self.outputfname) as f:
            return f.read()

    def test_convert_rounds_by_default_and_warns(self) -> None:
        self.assertEqual(self._convert_amount("-1.005"), 0)
        self.assertIn("<TRNAMT>-1.00</TRNAMT>", self._output())
        self.assertIn(
            "WARNING: TRNAMT -1.005 rounded to -1.00; set exact_amounts to keep it",
            self.log.getvalue().splitlines(),
        )

    def test_convert_exact_amounts_setting(self) -> None:
        for value in ("true", "yes", "1", "on", "True"):
            ret = self._convert_amount("-1.005", settings={"exact_amounts": value})
            self.assertEqual(ret, 0, value)
            self.assertIn("<TRNAMT>-1.005</TRNAMT>", self._output())
        ret = self._convert_amount("-1.005", settings={"exact_amounts": "false"})
        self.assertEqual(ret, 0)
        self.assertIn("<TRNAMT>-1.00</TRNAMT>", self._output())

    def test_convert_exact_amounts_flag_overrides_the_setting(self) -> None:
        self.assertEqual(self._convert_amount("-1.005", "--exact-amounts"), 0)
        self.assertIn("<TRNAMT>-1.005</TRNAMT>", self._output())
        ret = self._convert_amount(
            "-1.005", "--no-exact-amounts", settings={"exact_amounts": "true"}
        )
        self.assertEqual(ret, 0)
        self.assertIn("<TRNAMT>-1.00</TRNAMT>", self._output())

    def test_convert_invalid_exact_amounts_setting(self) -> None:
        ret = self._convert_amount("-1.005", settings={"exact_amounts": "maybe"})
        self.assertEqual(ret, 1)
        self.assertEqual(self._output(), "previous output")
        self.assertIn("exact_amounts must be true or false", self.log.getvalue())

    def test_convert_unwritable_exact_amount_keeps_output(self) -> None:
        self.assertEqual(self._convert_amount("1e-31", "--exact-amounts"), 1)
        self.assertEqual(self._output(), "previous output")
        self.assertIn("TRNAMT", self.log.getvalue())

    def test_convert_bad_source_date_epoch_keeps_output(self) -> None:
        inputfname = os.path.join(self.tmpdir, "input")
        outputfname = os.path.join(self.tmpdir, "output")
        with open(outputfname, "w") as f:
            f.write("previous output")
        args = _convert_args(inputfname, outputfname)

        parser = mock.Mock()
        parser.parse.return_value = statement.Statement()

        sample_plugin = mock.Mock()
        sample_plugin.get_parser.return_value = parser

        noconfigpatch = mock.patch("ofxstatement.configuration.read", return_value=None)
        pluginpatch = mock.patch(
            "ofxstatement.plugin.get_plugin", return_value=sample_plugin
        )
        envpatch = mock.patch.dict(os.environ, {"SOURCE_DATE_EPOCH": "yesterday"})

        with noconfigpatch, pluginpatch, envpatch:
            ret = tool.convert(args)

        self.assertEqual(ret, 1)
        with open(outputfname) as f:
            self.assertEqual(f.read(), "previous output")
        self.assertIn("SOURCE_DATE_EPOCH", self.log.getvalue())

    def test_convert_to_stdout(self) -> None:
        args = _convert_args(os.path.join(self.tmpdir, "input"), "-")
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

    def test_convert_closes_csv_parser_file(self) -> None:
        inputfname = os.path.join(self.tmpdir, "input.csv")
        outputfname = os.path.join(self.tmpdir, "output.ofx")
        with open(inputfname, "w", encoding="utf-8") as f:
            f.write('"2026-01-01","Payee","Memo",10.00,"1"\n')

        for fail in (False, True):
            with self.subTest(fail=fail):
                fin = open(inputfname, "r", encoding="utf-8")
                csv_parser = parser.CsvStatementParser(fin)
                csv_parser.mappings = {
                    "date": 0,
                    "payee": 1,
                    "memo": 2,
                    "amount": 3,
                    "id": 4,
                }
                if fail:
                    csv_parser.parse = mock.Mock(  # type: ignore[method-assign]
                        side_effect=exceptions.ParseError(1, "bad row")
                    )

                sample_plugin = mock.Mock()
                sample_plugin.get_parser.return_value = csv_parser
                with (
                    mock.patch("ofxstatement.configuration.read", return_value=None),
                    mock.patch(
                        "ofxstatement.plugin.get_plugin", return_value=sample_plugin
                    ),
                ):
                    ret = tool.convert(_convert_args(inputfname, outputfname))

                self.assertTrue(fin.closed)
                self.assertEqual(ret, 2 if fail else 0)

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
