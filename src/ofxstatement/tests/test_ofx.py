from unittest import TestCase
import xml.dom.minidom
from decimal import Decimal

from datetime import datetime, timezone, timedelta

from ofxstatement.statement import Statement, StatementLine, BankAccount, Currency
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
        statement.credit_card = True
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
        statement.credit_card = False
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

    def test_card_statement_without_transactions_is_written(self) -> None:
        statement = self._statement()
        statement.lines = []
        statement.end_balance = Decimal("0.00")
        xml = self._xml(statement)
        self.assertIn(
            "<CCACCTFROM><ACCTID>CARD1</ACCTID></CCACCTFROM>"
            "<BANKTRANLIST><DTSTART>20210101</DTSTART><DTEND>20210131</DTEND>"
            "</BANKTRANLIST><LEDGERBAL><BALAMT>0.00</BALAMT>",
            xml,
        )

    def test_bank_statement_without_transactions_is_still_skipped(self) -> None:
        statement = self._statement()
        statement.credit_card = False
        statement.lines = []
        self.assertNotIn("BANKMSGSRSV1", self._xml(statement))

    def test_card_statement_without_transactions_or_period(self) -> None:
        statement = self._statement()
        statement.lines = []
        statement.start_date = None
        xml = self._xml(statement)
        self.assertIn("<CCACCTFROM><ACCTID>CARD1</ACCTID></CCACCTFROM><LEDGERBAL>", xml)
        self.assertNotIn("BANKTRANLIST", xml)

    def test_card_statement_without_transactions_or_balance_is_skipped(
        self,
    ) -> None:
        for field in ("end_balance", "end_date"):
            statement = self._statement()
            statement.lines = []
            setattr(statement, field, None)
            self.assertNotIn("CREDITCARDMSGSRSV1", self._xml(statement), field)


class DateTimeFormatTest(TestCase):
    def _dtposted(self, dt: datetime) -> str:
        statement = Statement("BID", "ACCID", "EUR")
        statement.lines.append(StatementLine("1", dt, "memo", Decimal("1.00")))
        xml = ofx.OfxWriter(statement).toxml()
        start = xml.index("<DTPOSTED>") + len("<DTPOSTED>")
        return xml[start : xml.index("</DTPOSTED>")]

    def test_naive_midnight_is_a_date(self) -> None:
        self.assertEqual(self._dtposted(datetime(2021, 1, 1)), "20210101")

    def test_utc_midnight_keeps_its_time(self) -> None:
        dt = datetime(2021, 1, 1, tzinfo=timezone.utc)
        self.assertEqual(self._dtposted(dt), "20210101000000.000[0.0]")

    def test_utc_noon_has_milliseconds_before_the_zone(self) -> None:
        # A zone may only follow a full time: every UTC-aware datetime is
        # written with milliseconds, not only midnight.
        dt = datetime(2021, 1, 1, 12, 0, tzinfo=timezone.utc)
        self.assertEqual(self._dtposted(dt), "20210101120000.000[0.0]")

    def test_offset_midnight_keeps_its_time(self) -> None:
        dt = datetime(2021, 1, 1, tzinfo=timezone(timedelta(hours=1)))
        self.assertEqual(self._dtposted(dt), "20210101000000.000[1.0]")
