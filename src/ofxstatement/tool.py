"""Command line tool for converting statements to OFX format"""

import os
import argparse
import configparser
import shlex
import subprocess
import logging
import platform
import sys

from importlib.metadata import version


from ofxstatement import ui, configuration, plugin, ofx, exceptions

log = logging.getLogger(__name__)


def get_version() -> str:
    return version("ofxstatement")


def configure_logging(args: argparse.Namespace) -> None:
    format = "%(levelname)s: %(message)s"
    arg_level = logging.DEBUG if args.debug else logging.INFO
    logging.basicConfig(format=format, level=arg_level)


def make_args_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Tool to convert proprietary bank statement " + "to OFX format."
    )
    parser.add_argument(
        "--version",
        action="version",
        version="%%(prog)s %s" % get_version(),
        help="show current version",
    )
    parser.add_argument(
        "-d",
        "--debug",
        action="store_true",
        default=False,
        help="show debugging information",
    )

    subparsers = parser.add_subparsers(title="action")

    # convert
    parser_convert = subparsers.add_parser("convert", help="convert to OFX")

    parser_convert.add_argument(
        "-c",
        "--config",
        metavar="myconfig.ini",
        default=None,
        help="custom config file to use",
    )
    parser_convert.add_argument(
        "-t",
        "--type",
        required=True,
        help=(
            "input file type. This is a section in "
            "the config file or plugin name if you "
            "have no config file."
        ),
    )
    parser_convert.add_argument(
        "-p",
        "--pretty",
        action="store_true",
        default=False,
        help="produce pretty xml with nested tags properly indented.",
    )
    parser_convert.add_argument(
        "--exact-amounts",
        action=argparse.BooleanOptionalAction,
        default=None,
        help=(
            "write amounts with all their decimals instead of rounding them "
            "to their field's precision (2 for cash amounts). Overrides the "
            "exact_amounts setting of the configuration section."
        ),
    )
    parser_convert.add_argument("input", help="input file to process")
    parser_convert.add_argument(
        "output",
        help=(
            "output (OFX) file to produce where a minus (-) "
            "means writing to standard output instead"
        ),
    )
    parser_convert.set_defaults(func=convert)

    # list-plugins
    parser_list = subparsers.add_parser("list-plugins", help="list available plugins")
    parser_list.set_defaults(func=list_plugins)

    # edit-config
    parser_edit = subparsers.add_parser(
        "edit-config", help=("open configuration file in " "default editor")
    )
    parser_edit.set_defaults(func=edit_config)

    return parser


def list_plugins(args: argparse.Namespace) -> None:
    available_plugins = plugin.list_plugins()
    if not available_plugins:
        print("No plugins available. Install plugin eggs or create your own.")
        print("See https://github.com/kedder/ofxstatement for more info.")

    else:
        print("The following plugins are available: ")
        print("")
        for name, plclass in available_plugins:
            if plclass.__doc__:
                title = plclass.__doc__.splitlines()[0]
            else:
                title = ""
            print("  %-16s %s" % (name, title))


def edit_config(args: argparse.Namespace) -> None:
    editors = {"Linux": "vim", "Darwin": "vi", "Windows": "notepad"}
    editor = os.environ.get("EDITOR", editors[platform.system()])
    configfname = configuration.get_default_location()
    configdir = os.path.dirname(configfname)
    if not os.path.exists(configdir):
        log.info("Creating configuration directory: %s" % configdir)
        os.makedirs(configdir, mode=0o700)
    log.info("Running editor: %s %s" % (editor, configfname))
    subprocess.call(shlex.split(editor, posix=(os.name == "posix")) + [configfname])


def convert(args: argparse.Namespace) -> int:
    appui = ui.UI()
    config = configuration.read(args.config)

    if config is None:
        # No configuration mode
        settings = {}
        pname = args.type
    else:
        # Configuration is loaded
        if args.type not in config:
            log.error("No section '%s' in config file." % args.type)
            log.error(
                "Edit configuration using ofxstatement edit-config and "
                "add section [%s]." % args.type
            )
            return 1  # error

        settings = dict(config[args.type])

        pname = settings.get("plugin", None)
        if not pname:
            log.error("Specify 'plugin' setting for section [%s]" % args.type)
            return 1  # error

    # pick and configure plugin
    try:
        p = plugin.get_plugin(pname, appui, settings)
    except plugin.PluginNotRegistered:
        log.error("No plugin named '%s' is found" % pname)
        return 1  # error

    # process the input and produce output
    parser = p.get_parser(args.input)
    try:
        try:
            statement = parser.parse()
        except exceptions.ParseError as e:
            log.error("Parse error on line %s: %s" % (e.lineno, e.message))
            return 2  # parse error
    finally:
        close = getattr(parser, "close", None)
        if callable(close):
            close()

    # Validate the statement
    try:
        statement.assert_valid()
    except exceptions.ValidationError as e:
        log.error("Statement validation error: %s" % (e.message))
        return 2  # Validation error

    encoding = settings.get("encoding", "utf-8")
    exact = args.exact_amounts
    if exact is None:
        value = settings.get("exact_amounts", "false")
        if value.lower() not in configparser.ConfigParser.BOOLEAN_STATES:
            log.error("exact_amounts must be true or false, not %r" % value)
            return 1  # error
        exact = configparser.ConfigParser.BOOLEAN_STATES[value.lower()]
    to_file = args.output and args.output != "-"
    # Build and encode the whole document before opening the output, so a
    # failure while building or encoding it never truncates an existing file.
    try:
        writer = ofx.OfxWriter(statement, exact_amounts=exact)
        xml = writer.toxml(pretty=args.pretty, encoding=encoding)
        if to_file:
            # A file is written in the configured encoding (stdout uses its own).
            xml.encode(encoding)  # UnicodeEncodeError is a ValueError
    except (ValueError, LookupError) as e:
        log.error("Cannot write OFX: %s" % e)
        return 1  # error

    if to_file:
        try:
            if os.path.samefile(args.input, args.output):
                log.error("Input and output refer to the same file")
                return 1
        except FileNotFoundError:
            pass

        # Text mode: newlines are translated as before (CRLF on Windows).
        # encoding is required in cases when OS defaults to encoding which
        # doesn't support unicode characters, for example Windows defaults to
        # 'cp1252'
        with open(args.output, "w", encoding=encoding) as out:
            out.write(xml)
    else:
        sys.stdout.write(xml)

    n_lines = len(statement.lines)
    n_invest_lines = len(statement.invest_lines)
    log.info(
        "Conversion completed: (%d line%s, %d invest-line%s) %s"
        % (
            n_lines,
            "s" if n_lines != 1 else "",
            n_invest_lines,
            "s" if n_invest_lines != 1 else "",
            args.input,
        )
    )
    return 0  # success


def run(argv=None) -> int:
    parser = make_args_parser()
    args = parser.parse_args(argv)
    configure_logging(args)

    if not hasattr(args, "func"):
        parser.print_usage()
        parser.exit(1)

    return args.func(args)
