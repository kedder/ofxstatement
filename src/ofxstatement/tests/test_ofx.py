import os
from typing import Any
from unittest import TestCase, mock
import xml.dom.minidom
from decimal import Decimal

from datetime import date, datetime, timezone, timedelta

from ofxstatement.statement import (
    ACCOUNT_TYPE,
    CREDIT_CARD_ACCOUNT_TYPE,
    BankAccount,
    Currency,
    InvestStatementLine,
    Statement,
    StatementLine,
    recalculate_balance,
)
from ofxstatement import ofx

SIMPLE_OFX = """
OFXHEADER:100
DATA:OFXSGML
VERSION:102
SECURITY:NONE
ENCODING:UNICODE
CHARSET:NONE
COMPRESSION:NONE
OLDFILEUID:NONE
NEWFILEUID:NONE

<OFX>
    <SIGNONMSGSRSV1>
        <SONRS>
            <STATUS>
                <CODE>0</CODE>
                <SEVERITY>INFO</SEVERITY>
            </STATUS>
            <DTSERVER>20120303000000</DTSERVER>
            <LANGUAGE>ENG</LANGUAGE>
        </SONRS>
    </SIGNONMSGSRSV1>
    <BANKMSGSRSV1>
        <STMTTRNRS>
            <TRNUID>0</TRNUID>
            <STATUS>
                <CODE>0</CODE>
                <SEVERITY>INFO</SEVERITY>
            </STATUS>
            <STMTRS>
                <CURDEF>LTL</CURDEF>
                <BANKACCTFROM>
                    <BANKID>BID</BANKID>
                    <BRANCHID>BRID</BRANCHID>
                    <ACCTID>ACCID</ACCTID>
                    <ACCTTYPE>CHECKING</ACCTTYPE>
                </BANKACCTFROM>
                <BANKTRANLIST>
                    <DTSTART/>
                    <DTEND/>
                    <STMTTRN>
                        <TRNTYPE>CHECK</TRNTYPE>
                        <DTPOSTED>20120212013025.200[-2.5]</DTPOSTED>
                        <TRNAMT>15.40</TRNAMT>
                        <FITID>1</FITID>
                        <MEMO>Sample 1</MEMO>
                    </STMTTRN>
                    <STMTTRN>
                        <TRNTYPE>CHECK</TRNTYPE>
                        <DTPOSTED>20120212104000</DTPOSTED>
                        <TRNAMT>25.00</TRNAMT>
                        <FITID>2</FITID>
                        <BANKACCTTO>
                            <BANKID>SNORAS</BANKID>
                            <BRANCHID>VNO</BRANCHID>
                            <ACCTID>LT1232</ACCTID>
                            <ACCTTYPE>CHECKING</ACCTTYPE>
                        </BANKACCTTO>
                        <MEMO>Sample 2</MEMO>
                        <CURRENCY>
                            <CURSYM>USD</CURSYM>
                        </CURRENCY>
                        <ORIGCURRENCY>
                            <CURRATE>3.4543</CURRATE>
                            <CURSYM>EUR</CURSYM>
                        </ORIGCURRENCY>
                    </STMTTRN>
                </BANKTRANLIST>
                <LEDGERBAL>
                    <BALAMT/>
                    <DTASOF/>
                </LEDGERBAL>
            </STMTRS>
        </STMTTRNRS>
    </BANKMSGSRSV1>
</OFX>
"""


def prettyPrint(xmlstr: str) -> str:
    headers, sep, payload = xmlstr.partition("\r\n\r\n")
    dom = xml.dom.minidom.parseString(payload)
    pretty_payload = dom.toprettyxml(indent="    ", newl="\r\n").replace(
        '<?xml version="1.0" ?>\r\n', ""
    )
    return headers + sep + pretty_payload


class OfxWriterTest(TestCase):
    def test_ofxWriter(self) -> None:
        # Create sample statement:
        statement = Statement(
            bank_id="BID", branch_id="BRID", account_id="ACCID", currency="LTL"
        )
        statement.lines.append(
            StatementLine(
                "1",
                datetime(
                    2012, 2, 12, 1, 30, 25, 200950, timezone(timedelta(hours=-2.5))
                ),
                "Sample 1",
                Decimal("15.4"),
            )
        )
        line = StatementLine(
            "2", datetime(2012, 2, 12, 10, 40, 0), "Sample 2", Decimal("25.0")
        )
        line.payee = ""
        line.bank_account_to = BankAccount("SNORAS", "LT1232")
        line.bank_account_to.branch_id = "VNO"
        line.currency = Currency("USD")
        line.orig_currency = Currency("EUR", Decimal("3.4543"))
        statement.lines.append(line)

        # Create writer:
        writer = ofx.OfxWriter(statement)

        # Set the generation time so it is always predictable
        writer.genTime = datetime(2012, 3, 3, 0, 0, 0)

        assert prettyPrint(writer.toxml()) == SIMPLE_OFX.lstrip().replace("\n", "\r\n")

    def test_ofxWriter_pretty(self) -> None:
        # GIVEN
        statement = Statement("BID", "ACCID", "LTL")
        writer = ofx.OfxWriter(statement)
        writer.genTime = datetime(2021, 9, 3, 0, 0, 0)

        # WHEN
        xml = writer.toxml(pretty=True)

        # THEN
        expected = [
            "OFXHEADER:100",
            "DATA:OFXSGML",
            "VERSION:102",
            "SECURITY:NONE",
            "ENCODING:UNICODE",
            "CHARSET:NONE",
            "COMPRESSION:NONE",
            "OLDFILEUID:NONE",
            "NEWFILEUID:NONE",
            "",
            "<OFX>",
            "  <SIGNONMSGSRSV1>",
            "    <SONRS>",
            "      <STATUS>",
            "        <CODE>0</CODE>",
            "        <SEVERITY>INFO</SEVERITY>",
            "      </STATUS>",
            "      <DTSERVER>20210903000000</DTSERVER>",
            "      <LANGUAGE>ENG</LANGUAGE>",
            "    </SONRS>",
            "  </SIGNONMSGSRSV1>",
            "</OFX>",
            "",
        ]

        assert xml.split("\r\n") == expected


class CreditCardTest(TestCase):
    def _statement(self) -> Statement:
        statement = Statement("BID", "CARD1", "EUR")
        statement.account_type = CREDIT_CARD_ACCOUNT_TYPE
        statement.start_date = datetime(2021, 1, 1)
        statement.end_date = datetime(2021, 1, 31)
        statement.end_balance = Decimal("-24.50")
        statement.lines.append(
            StatementLine("1", datetime(2021, 1, 2), "memo", Decimal("-24.50"))
        )
        return statement

    def _xml(self, statement: Statement) -> str:
        writer = ofx.OfxWriter(statement)
        writer.genTime = datetime(2021, 2, 1)
        return writer.toxml()

    def test_card_statement_is_written_as_ccstmtrs(self) -> None:
        xml = self._xml(self._statement())
        self.assertIn(
            "<CREDITCARDMSGSRSV1><CCSTMTTRNRS><TRNUID>0</TRNUID>"
            "<STATUS><CODE>0</CODE><SEVERITY>INFO</SEVERITY></STATUS>"
            "<CCSTMTRS><CURDEF>EUR</CURDEF>"
            "<CCACCTFROM><ACCTID>CARD1</ACCTID></CCACCTFROM>"
            "<BANKTRANLIST><DTSTART>20210101</DTSTART><DTEND>20210131</DTEND>",
            xml,
        )
        self.assertIn(
            "<LEDGERBAL><BALAMT>-24.50</BALAMT><DTASOF>20210131000000</DTASOF>"
            "</LEDGERBAL></CCSTMTRS></CCSTMTTRNRS></CREDITCARDMSGSRSV1></OFX>",
            xml,
        )
        self.assertNotIn("BANKMSGSRSV1", xml)
        self.assertNotIn("BANKID", xml)
        self.assertNotIn("ACCTTYPE", xml)

    def test_bank_statement_is_unchanged(self) -> None:
        statement = self._statement()
        statement.account_type = "CHECKING"
        xml = self._xml(statement)
        self.assertIn("<BANKMSGSRSV1><STMTTRNRS>", xml)
        self.assertIn(
            "<BANKACCTFROM><BANKID>BID</BANKID><ACCTID>CARD1</ACCTID>"
            "<ACCTTYPE>CHECKING</ACCTTYPE></BANKACCTFROM>",
            xml,
        )
        self.assertNotIn("CREDITCARDMSGSRSV1", xml)

    def test_fi_is_written_in_signon(self) -> None:
        statement = self._statement()
        statement.fi_org = "Example Card Issuer"
        statement.fi_id = "1234"
        self.assertIn(
            "<LANGUAGE>ENG</LANGUAGE><FI><ORG>Example Card Issuer</ORG>"
            "<FID>1234</FID></FI></SONRS>",
            self._xml(statement),
        )

    def test_fi_without_fid(self) -> None:
        statement = self._statement()
        statement.fi_org = "Example Card Issuer"
        self.assertIn(
            "<FI><ORG>Example Card Issuer</ORG></FI></SONRS>", self._xml(statement)
        )

    def test_no_fi_by_default(self) -> None:
        self.assertNotIn("<FI>", self._xml(self._statement()))

    def test_card_type_is_not_a_bank_account_type(self) -> None:
        self.assertNotIn(CREDIT_CARD_ACCOUNT_TYPE, ACCOUNT_TYPE)


class EmptyStatementTest(TestCase):
    """A statement without transactions is written if it states its closing
    balance, whatever the account type."""

    TYPES = {"CHECKING": "STMTRS", CREDIT_CARD_ACCOUNT_TYPE: "CCSTMTRS"}

    def _statement(self, account_type: str) -> Statement:
        statement = Statement("BID", "ACC1", "EUR", account_type=account_type)
        statement.start_date = datetime(2021, 1, 1)
        statement.end_date = datetime(2021, 1, 31)
        statement.end_balance = Decimal("12.50")
        return statement

    def _xml(self, statement: Statement) -> str:
        writer = ofx.OfxWriter(statement)
        writer.genTime = datetime(2021, 2, 1)
        return writer.toxml()

    def test_written_with_its_period_and_balance(self) -> None:
        for account_type, stmtrs in self.TYPES.items():
            xml = self._xml(self._statement(account_type))
            self.assertIn(
                "<BANKTRANLIST><DTSTART>20210101</DTSTART><DTEND>20210131</DTEND>"
                "</BANKTRANLIST><LEDGERBAL><BALAMT>12.50</BALAMT>"
                "<DTASOF>20210131000000</DTASOF></LEDGERBAL></%s>" % stmtrs,
                xml,
                account_type,
            )

    def test_bank_statement_keeps_its_account(self) -> None:
        xml = self._xml(self._statement("SAVINGS"))
        self.assertIn(
            "<BANKACCTFROM><BANKID>BID</BANKID><ACCTID>ACC1</ACCTID>"
            "<ACCTTYPE>SAVINGS</ACCTTYPE></BANKACCTFROM><BANKTRANLIST>",
            xml,
        )

    def test_without_a_period_start_the_list_is_left_out(self) -> None:
        for account_type, stmtrs in self.TYPES.items():
            statement = self._statement(account_type)
            statement.start_date = None
            xml = self._xml(statement)
            self.assertIn("<%s>" % stmtrs, xml, account_type)
            self.assertNotIn("BANKTRANLIST", xml, account_type)
            self.assertIn("<LEDGERBAL><BALAMT>12.50</BALAMT>", xml, account_type)

    def test_skipped_without_closing_balance_or_its_date(self) -> None:
        for account_type, stmtrs in self.TYPES.items():
            for field in ("end_balance", "end_date"):
                statement = self._statement(account_type)
                setattr(statement, field, None)
                xml = self._xml(statement)
                self.assertNotIn("<%s>" % stmtrs, xml, (account_type, field))

    def test_investment_statement_gets_no_bank_statement(self) -> None:
        statement = self._statement("CHECKING")
        line = InvestStatementLine("1", datetime(2021, 1, 5), "memo", "BUYSTOCK")
        line.security_id = "SEC1"
        line.units = Decimal("1")
        line.unit_price = Decimal("10")
        line.amount = Decimal("-10")
        statement.invest_lines.append(line)
        xml = self._xml(statement)
        self.assertIn("INVSTMTMSGSRSV1", xml)
        self.assertNotIn("BANKMSGSRSV1", xml)

    def test_empty_brokerage_statement_gets_no_bank_statement(self) -> None:
        statement = self._statement("CHECKING")
        statement.broker_id = "BROKER"
        self.assertNotIn("STMTRS", self._xml(statement))

    def test_recalculated_balance_cannot_make_one(self) -> None:
        # recalculate_balance() needs lines: it cannot set a balance that
        # would make an empty statement appear.
        statement = Statement("BID", "ACC1", "EUR")
        statement.end_date = datetime(2021, 1, 31)  # e.g. from the source
        with self.assertRaises(ValueError):
            recalculate_balance(statement)
        self.assertIsNone(statement.end_balance)
        self.assertNotIn("STMTRS", self._xml(statement))


class ExactAmountsTest(TestCase):
    def _statement(self) -> Statement:
        statement = Statement("BID", "ACCID", "EUR")
        statement.end_balance = Decimal("49.995")
        line = StatementLine("1", datetime(2021, 1, 2), "memo", Decimal("-50.005"))
        line.orig_currency = Currency("USD", Decimal("1.082345"))
        statement.lines.append(line)
        statement.lines.append(
            StatementLine("2", datetime(2021, 1, 3), "memo", Decimal("7"))
        )
        return statement

    def test_default_rounds_as_before(self) -> None:
        xml = ofx.OfxWriter(self._statement()).toxml()
        self.assertIn("<TRNAMT>-50.00</TRNAMT>", xml)
        self.assertIn("<BALAMT>50.00</BALAMT>", xml)
        self.assertIn("<CURRATE>1.0823</CURRATE>", xml)
        self.assertIn("<TRNAMT>7.00</TRNAMT>", xml)

    def test_exact_amounts_keep_every_decimal(self) -> None:
        xml = ofx.OfxWriter(self._statement(), exact_amounts=True).toxml()
        self.assertIn("<TRNAMT>-50.005</TRNAMT>", xml)
        self.assertIn("<BALAMT>49.995</BALAMT>", xml)
        self.assertIn("<CURRATE>1.082345</CURRATE>", xml)

    def test_exact_amounts_keep_the_minimum_precision(self) -> None:
        xml = ofx.OfxWriter(self._statement(), exact_amounts=True).toxml()
        self.assertIn("<TRNAMT>7.00</TRNAMT>", xml)

    def test_exact_amounts_change_nothing_for_whole_cents(self) -> None:
        statement = Statement("BID", "ACCID", "EUR")
        statement.end_balance = Decimal("10.5")
        statement.lines.append(
            StatementLine("1", datetime(2021, 1, 2), "memo", Decimal("-1.20"))
        )
        statement.lines.append(
            StatementLine("2", datetime(2021, 1, 2), "memo", Decimal("1.2300"))
        )
        statement.lines.append(
            StatementLine("3", datetime(2021, 1, 2), "memo", Decimal("1E+2"))
        )
        writers = [ofx.OfxWriter(statement), ofx.OfxWriter(statement, True)]
        for writer in writers:
            writer.genTime = datetime(2021, 5, 1)
        self.assertEqual(writers[0].toxml(), writers[1].toxml())

    def test_exact_amount_longer_than_ofx_allows_is_an_error(self) -> None:
        statement = Statement("BID", "ACCID", "EUR")
        statement.lines.append(
            StatementLine("1", datetime(2021, 1, 2), "memo", Decimal("1e-31"))
        )
        with self.assertRaises(ValueError):
            ofx.OfxWriter(statement, exact_amounts=True).toxml()

    def test_exact_amount_at_the_limit_is_written_unrounded(self) -> None:
        value = "1.234567890123456789012345678901"  # 32 characters
        statement = Statement("BID", "ACCID", "EUR")
        statement.lines.append(
            StatementLine("1", datetime(2021, 1, 2), "memo", Decimal(value))
        )
        xml = ofx.OfxWriter(statement, exact_amounts=True).toxml()
        self.assertIn("<TRNAMT>%s</TRNAMT>" % value, xml)

    def test_default_mode_reports_the_first_rounding(self) -> None:
        with self.assertLogs("ofxstatement.ofx", "WARNING") as logs:
            ofx.OfxWriter(self._statement()).toxml()
        self.assertEqual(
            logs.output,
            [
                "WARNING:ofxstatement.ofx:TRNAMT -50.005 rounded to -50.00; "
                "set exact_amounts to keep it"
            ],
        )

    def test_no_report_when_nothing_is_rounded(self) -> None:
        statement = Statement("BID", "ACCID", "EUR")
        statement.lines.append(
            StatementLine("1", datetime(2021, 1, 2), "memo", Decimal("-1.20"))
        )
        with self.assertNoLogs("ofxstatement.ofx", "WARNING"):
            ofx.OfxWriter(statement).toxml()
            ofx.OfxWriter(self._statement(), exact_amounts=True).toxml()

    def test_float_and_int_amounts_are_accepted(self) -> None:
        # Not what the annotations ask for, but existing plugins use them.
        amounts: Any = [-100.1, 7]
        for exact in (False, True):
            statement = Statement("BID", "ACCID", "EUR")
            statement.end_balance = amounts[0]
            for amount in amounts:
                statement.lines.append(
                    StatementLine("1", datetime(2021, 1, 2), "memo", amount)
                )
            with self.assertNoLogs("ofxstatement.ofx", "WARNING"):
                xml = ofx.OfxWriter(statement, exact_amounts=exact).toxml()
            self.assertIn("<TRNAMT>-100.10</TRNAMT>", xml)
            self.assertIn("<TRNAMT>7.00</TRNAMT>", xml)
            self.assertIn("<BALAMT>-100.10</BALAMT>", xml)

    def test_exact_amount_without_its_trailing_zeros(self) -> None:
        statement = Statement("BID", "ACCID", "EUR")
        statement.lines.append(
            StatementLine("1", datetime(2021, 1, 2), "memo", Decimal("-1.0050"))
        )
        xml = ofx.OfxWriter(statement, exact_amounts=True).toxml()
        self.assertIn("<TRNAMT>-1.005</TRNAMT>", xml)

    def test_exact_mode_refuses_non_finite_amounts(self) -> None:
        for value in ("NaN", "Infinity", "-Infinity"):
            statement = Statement("BID", "ACCID", "EUR")
            statement.lines.append(
                StatementLine("1", datetime(2021, 1, 2), "memo", Decimal(value))
            )
            with self.assertRaises(ValueError, msg=value):
                ofx.OfxWriter(statement, exact_amounts=True).toxml()


class GenerationTimeTest(TestCase):
    def _statement(self) -> Statement:
        statement = Statement("BID", "ACCID", "EUR")
        statement.lines.append(
            StatementLine("1", datetime(2021, 1, 2), "memo", Decimal("1.00"))
        )
        return statement

    def test_source_date_epoch_sets_dtserver(self) -> None:
        with mock.patch.dict("os.environ", {"SOURCE_DATE_EPOCH": "1609459200"}):
            xml = ofx.OfxWriter(self._statement()).toxml()
        self.assertIn("<DTSERVER>20210101000000</DTSERVER>", xml)

    def test_source_date_epoch_makes_output_reproducible(self) -> None:
        with mock.patch.dict("os.environ", {"SOURCE_DATE_EPOCH": "1609459200"}):
            first = ofx.OfxWriter(self._statement()).toxml()
            second = ofx.OfxWriter(self._statement()).toxml()
        self.assertEqual(first, second)

    def test_without_source_date_epoch_dtserver_is_now(self) -> None:
        env = dict(os.environ)
        env.pop("SOURCE_DATE_EPOCH", None)
        with mock.patch.dict("os.environ", env, clear=True):
            before = datetime.now().replace(microsecond=0)
            writer = ofx.OfxWriter(self._statement())
            after = datetime.now()
        self.assertTrue(before <= writer.genTime <= after)

    def test_malformed_source_date_epoch_is_an_error(self) -> None:
        for value in (
            "",
            "abc",
            "-1",
            "+5",
            " 12",
            "1_000",
            "1.5",
            "\uff11\uff12",
            "99999999999999999999",
        ):
            with mock.patch.dict("os.environ", {"SOURCE_DATE_EPOCH": value}):
                with self.assertRaises(ValueError, msg=value):
                    ofx.OfxWriter(self._statement())


class DateTimeFormatTest(TestCase):
    def _dtposted(self, dt: datetime) -> str:
        statement = Statement("BID", "ACCID", "EUR")
        statement.lines.append(StatementLine("1", dt, "memo", Decimal("1.00")))
        xml = ofx.OfxWriter(statement).toxml()
        start = xml.index("<DTPOSTED>") + len("<DTPOSTED>")
        return xml[start : xml.index("</DTPOSTED>")]

    def test_naive_midnight_is_a_date(self) -> None:
        self.assertEqual(self._dtposted(datetime(2021, 1, 1)), "20210101")

    def test_plain_date_is_accepted(self) -> None:
        # Not what the annotations ask for, but existing plugins use it.
        day: Any = date(2021, 1, 1)
        statement = Statement("BID", "ACCID", "EUR")
        statement.end_date = day
        statement.lines.append(StatementLine("1", day, "memo", Decimal("1.00")))
        xml = ofx.OfxWriter(statement).toxml()
        self.assertIn("<DTEND>20210101</DTEND>", xml)
        self.assertIn("<DTPOSTED>20210101</DTPOSTED>", xml)
        self.assertIn("<DTASOF>20210101000000</DTASOF>", xml)

    def test_utc_midnight_keeps_its_time(self) -> None:
        dt = datetime(2021, 1, 1, tzinfo=timezone.utc)
        self.assertEqual(self._dtposted(dt), "20210101000000.000[0]")

    def test_utc_noon_has_milliseconds_before_the_zone(self) -> None:
        # A zone may only follow a full time: every UTC-aware datetime is
        # written with milliseconds, not only midnight.
        dt = datetime(2021, 1, 1, 12, 0, tzinfo=timezone.utc)
        self.assertEqual(self._dtposted(dt), "20210101120000.000[0]")

    def test_offset_midnight_keeps_its_time(self) -> None:
        dt = datetime(2021, 1, 1, tzinfo=timezone(timedelta(hours=1)))
        self.assertEqual(self._dtposted(dt), "20210101000000.000[1]")

    def test_offset_has_decimals_only_for_part_of_an_hour(self) -> None:
        for hours, offset in ((-5, "-5"), (10, "10"), (5.5, "5.5"), (-3.5, "-3.5")):
            with self.subTest(hours=hours):
                dt = datetime(
                    2021, 1, 1, 12, 0, tzinfo=timezone(timedelta(hours=hours))
                )
                self.assertEqual(self._dtposted(dt), f"20210101120000.000[{offset}]")
