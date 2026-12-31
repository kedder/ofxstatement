import codecs
import logging
import os
from typing import Optional, Union
from datetime import datetime, date, time, timedelta
from decimal import Decimal

from xml.etree import ElementTree as etree
from xml.dom import minidom

from ofxstatement.statement import (
    Statement,
    StatementLine,
    InvestStatementLine,
    BankAccount,
    Currency,
    CREDIT_CARD_ACCOUNT_TYPE,
)

log = logging.getLogger(__name__)

# OFX's limit for an amount field (A-32).
MAX_AMOUNT_LENGTH = 32


def generation_time() -> datetime:
    """The time written as DTSERVER.

    The current time, unless SOURCE_DATE_EPOCH is set
    (https://reproducible-builds.org/specs/source-date-epoch/): then that
    timestamp, in UTC, so converting the same input twice gives the same bytes.
    """
    epoch = os.environ.get("SOURCE_DATE_EPOCH")
    if epoch is None:
        return datetime.now()
    try:
        # The spec's format is that of `date +%s`: ASCII digits only. int()
        # alone would also take "1_000", " 12", "+5" or non-ASCII digits.
        if not (epoch.isascii() and epoch.isdigit()):
            raise ValueError
        seconds = int(epoch)
        # Not fromtimestamp(): that is limited by the platform's time_t.
        return datetime(1970, 1, 1) + timedelta(seconds=seconds)
    except (ValueError, OverflowError):
        raise ValueError(
            "SOURCE_DATE_EPOCH must be a non-negative integer number of seconds, "
            "got %r" % epoch
        ) from None


class OfxWriter(object):
    def __init__(self, statement: Statement, exact_amounts: bool = False) -> None:
        self.statement = statement
        # Off: amounts are rounded to their field's precision (2 decimals for
        # cash amounts). On: an amount with more decimals is written with all
        # of them, so the output never differs from the parsed value. Off,
        # the first amount that rounding changes is reported once.
        self.exact_amounts = exact_amounts
        self._rounding_reported = False
        self.genTime = generation_time()
        self.tb = etree.TreeBuilder()
        self.default_float_precision = 2
        self.invest_transactions_float_precision = 5

    def toxml(self, pretty: bool = False, encoding: str = "utf-8") -> str:
        et = self.buildDocument()
        root = et.getroot()
        assert root is not None
        xmlstring = etree.tostring(root, "unicode")
        if pretty:
            dom = minidom.parseString(xmlstring)
            xmlstring = dom.toprettyxml(indent="  ", newl="\r\n")
            xmlstring = xmlstring.replace('<?xml version="1.0" ?>', "").lstrip()

        codec = codecs.lookup(encoding)
        if codec.name == "utf-8":
            encoding_name = "UNICODE"
            charset_name = "NONE"
        elif codec.name.startswith("cp"):
            encoding_name = "USASCII"
            charset_name = codec.name[2:]
        else:
            # This is non-standard, because according to the OFX spec the
            # CHARSET should be the codepage number. We handle this gracefully,
            # since the only alternative is throwing an error here.
            encoding_name = "USASCII"
            charset_name = codec.name.upper()

        header = (
            "OFXHEADER:100\r\n"
            "DATA:OFXSGML\r\n"
            "VERSION:102\r\n"
            "SECURITY:NONE\r\n"
            f"ENCODING:{encoding_name}\r\n"
            f"CHARSET:{charset_name}\r\n"
            "COMPRESSION:NONE\r\n"
            "OLDFILEUID:NONE\r\n"
            "NEWFILEUID:NONE\r\n"
            "\r\n"
        )

        return header + xmlstring

    def buildDocument(self) -> etree.ElementTree:
        tb = self.tb
        tb.start("OFX", {})

        self.buildSignon()

        self.buildTransactionList()

        tb.end("OFX")
        return etree.ElementTree(tb.close())

    def buildSignon(self) -> None:
        tb = self.tb
        tb.start("SIGNONMSGSRSV1", {})
        tb.start("SONRS", {})
        tb.start("STATUS", {})
        self.buildText("CODE", "0")
        self.buildText("SEVERITY", "INFO")
        tb.end("STATUS")

        self.buildDateTime("DTSERVER", self.genTime)
        self.buildText("LANGUAGE", "ENG")
        if self.statement.fi_org:
            tb.start("FI", {})
            self.buildText("ORG", self.statement.fi_org)
            self.buildText("FID", self.statement.fi_id)
            tb.end("FI")

        tb.end("SONRS")
        tb.end("SIGNONMSGSRSV1")

    def buildTransactionList(self) -> None:
        # A statement is written even without transactions if it states its
        # closing balance: that balance is then the statement's content. The
        # plugin set it deliberately (recalculate_balance() cannot produce
        # one without lines). A brokerage statement's balance is its own.
        st = self.statement
        empty = not st.lines and not st.invest_lines and not st.broker_id
        if st.lines or (empty and st.end_balance is not None and st.end_date):
            self.buildBankTransactionList()

        if self.statement.invest_lines:
            self.buildInvestTransactionList()

    def buildBankTransactionList(self) -> None:
        tb = self.tb
        card = self.statement.account_type == CREDIT_CARD_ACCOUNT_TYPE
        msgset, trnrs, stmtrs = (
            ("CREDITCARDMSGSRSV1", "CCSTMTTRNRS", "CCSTMTRS")
            if card
            else ("BANKMSGSRSV1", "STMTTRNRS", "STMTRS")
        )
        tb.start(msgset, {})
        tb.start(trnrs, {})

        self.buildText("TRNUID", "0")
        tb.start("STATUS", {})
        self.buildText("CODE", "0")
        self.buildText("SEVERITY", "INFO")
        tb.end("STATUS")

        tb.start(stmtrs, {})
        self.buildText("CURDEF", self.statement.currency)
        if card:
            tb.start("CCACCTFROM", {})
            self.buildText("ACCTID", self.statement.account_id, False)
            tb.end("CCACCTFROM")
        else:
            tb.start("BANKACCTFROM", {})
            self.buildText("BANKID", self.statement.bank_id, False)
            self.buildText("BRANCHID", self.statement.branch_id)
            self.buildText("ACCTID", self.statement.account_id, False)
            self.buildText("ACCTTYPE", self.statement.account_type)
            tb.end("BANKACCTFROM")

        # The list is optional: a statement without transactions has one
        # only if it can state its period.
        st = self.statement
        if st.lines or (st.start_date and st.end_date):
            tb.start("BANKTRANLIST", {})
            self.buildDateTime("DTSTART", st.start_date, False, True)
            self.buildDateTime("DTEND", st.end_date, False, True)

            for line in st.lines:
                self.buildBankTransaction(line)

            tb.end("BANKTRANLIST")

        tb.start("LEDGERBAL", {})
        self.buildAmount("BALAMT", self.statement.end_balance, False)
        self.buildDateTime("DTASOF", self.statement.end_date, False)
        tb.end("LEDGERBAL")

        tb.end(stmtrs)
        tb.end(trnrs)
        tb.end(msgset)

    def buildBankTransaction(self, line: StatementLine) -> None:
        tb = self.tb
        tb.start("STMTTRN", {})

        self.buildText("TRNTYPE", line.trntype)
        self.buildDateTime("DTPOSTED", line.date, omitEmptyTime=True)
        self.buildDateTime("DTUSER", line.date_user, omitEmptyTime=True)
        self.buildAmount("TRNAMT", line.amount)
        self.buildText("FITID", line.id)
        self.buildText("CHECKNUM", line.check_no)
        self.buildText("REFNUM", line.refnum)
        self.buildText("NAME", line.payee)
        if line.bank_account_to:
            tb.start("BANKACCTTO", {})
            self.buildBankAccount(line.bank_account_to)
            tb.end("BANKACCTTO")
        self.buildText("MEMO", line.memo)
        if line.currency is not None:
            self.buildCurrency("CURRENCY", line.currency)
        if line.orig_currency is not None:
            self.buildCurrency("ORIGCURRENCY", line.orig_currency)

        tb.end("STMTTRN")

    def buildCurrency(self, tag: str, currency: Currency) -> None:
        # OFX defines the aggregate as (CURRATE, CURSYM).
        self.tb.start(tag, {})
        self.buildAmount("CURRATE", currency.rate, precision=4)
        self.buildText("CURSYM", currency.symbol)
        self.tb.end(tag)

    def buildInvestTransactionList(self) -> None:
        tb = self.tb
        tb.start("SECLISTMSGSRSV1", {})
        tb.start("SECLIST", {})

        # get unique tickers
        for security_id in dict.fromkeys(
            map(lambda x: x.security_id, self.statement.invest_lines)
        ):
            if security_id is None:
                continue
            tb.start("STOCKINFO", {})
            tb.start("SECINFO", {})
            tb.start("SECID", {})
            self.buildText("UNIQUEID", security_id)
            self.buildText("UNIQUEIDTYPE", "TICKER")
            tb.end("SECID")
            self.buildText("SECNAME", security_id)
            self.buildText("TICKER", security_id)
            tb.end("SECINFO")
            tb.end("STOCKINFO")

        tb.end("SECLIST")
        tb.end("SECLISTMSGSRSV1")

        tb.start("INVSTMTMSGSRSV1", {})
        tb.start("INVSTMTTRNRS", {})

        self.buildText("TRNUID", "0")
        tb.start("STATUS", {})
        self.buildText("CODE", "0")
        self.buildText("SEVERITY", "INFO")
        tb.end("STATUS")

        tb.start("INVSTMTRS", {})
        self.buildDateTime("DTASOF", self.statement.end_date, False)
        self.buildText("CURDEF", self.statement.currency)
        tb.start("INVACCTFROM", {})
        self.buildText("BROKERID", self.statement.broker_id, False)
        self.buildText("ACCTID", self.statement.account_id, False)
        tb.end("INVACCTFROM")

        tb.start("INVTRANLIST", {})
        self.buildDateTime("DTSTART", self.statement.start_date, False, True)
        self.buildDateTime("DTEND", self.statement.end_date, False, True)

        for line in self.statement.invest_lines:
            self.buildInvestTransaction(line)

        tb.end("INVTRANLIST")

        tb.start("INVBAL", {})
        self.buildAmount("AVAILCASH", self.statement.end_balance, False)
        tb.start("BAL", {})
        self.buildText("NAME", "TOTAL CASH")
        self.buildAmount("VALUE", self.statement.end_balance, False)
        self.buildDateTime("DTASOF", self.statement.end_date, False)
        tb.end("BAL")
        tb.end("INVBAL")

        tb.end("INVSTMTRS")
        tb.end("INVSTMTTRNRS")
        tb.end("INVSTMTMSGSRSV1")

    def buildInvestTransaction(self, line: InvestStatementLine) -> None:
        # invest transactions must always have trntype
        if line.trntype is None:
            return

        tb = self.tb

        if line.trntype == "INVBANKTRAN":
            tb.start(line.trntype, {})
            bankTran = StatementLine(line.id, line.date, line.memo, line.amount)
            bankTran.trntype = line.trntype_detailed
            self.buildBankTransaction(bankTran)
            self.buildText("SUBACCTFUND", "OTHER")
            tb.end(line.trntype)
            return

        tran_type_detailed_tag_name = None
        inner_tran_type_tag_name = None
        if line.trntype.startswith("BUY"):
            inner_tran_type_tag_name = "INVBUY"
            if line.trntype == "BUYMF" or line.trntype == "BUYSTOCK":
                tran_type_detailed_tag_name = "BUYTYPE"
        elif line.trntype.startswith("SELL"):
            inner_tran_type_tag_name = "INVSELL"
            if line.trntype == "SELLMF" or line.trntype == "SELLSTOCK":
                tran_type_detailed_tag_name = "SELLTYPE"
        elif line.trntype == "INCOME":
            tran_type_detailed_tag_name = "INCOMETYPE"
            inner_tran_type_tag_name = (
                None  # income transactions don't have an envelope element
            )
        elif line.trntype == "TRANSFER":
            tran_type_detailed_tag_name = "TFERACTION"
            inner_tran_type_tag_name = None
        else:
            # INVEXPENSE transactions don't have details or an envelope
            tran_type_detailed_tag_name = None
            inner_tran_type_tag_name = None

        tb.start(line.trntype, {})
        if tran_type_detailed_tag_name:
            self.buildText(tran_type_detailed_tag_name, line.trntype_detailed, False)

        if inner_tran_type_tag_name:
            tb.start(inner_tran_type_tag_name, {})

        tb.start("INVTRAN", {})
        self.buildText("FITID", line.id)
        self.buildDateTime("DTTRADE", line.date, False, True)
        self.buildText("MEMO", line.memo)
        tb.end("INVTRAN")

        tb.start("SECID", {})
        self.buildText("UNIQUEID", line.security_id, False)
        self.buildText("UNIQUEIDTYPE", "TICKER")
        tb.end("SECID")

        self.buildText("SUBACCTSEC", "OTHER")
        if line.trntype != "TRANSFER":
            self.buildText("SUBACCTFUND", "OTHER")

        if line.fees:
            if line.trntype == "INCOME":
                self.buildAmount(
                    "WITHHOLDING",
                    line.fees,
                    False,
                    precision=self.invest_transactions_float_precision,
                )
            else:
                self.buildAmount(
                    "FEES",
                    line.fees,
                    False,
                    precision=self.invest_transactions_float_precision,
                )

        self.buildAmount(
            "UNITPRICE",
            line.unit_price,
            precision=self.invest_transactions_float_precision,
        )
        self.buildAmount(
            "UNITS",
            line.units,
            precision=self.invest_transactions_float_precision,
        )

        self.buildAmount("TOTAL", line.amount)

        if inner_tran_type_tag_name:
            tb.end(inner_tran_type_tag_name)
        tb.end(line.trntype)

    def buildBankAccount(self, account: BankAccount) -> None:
        self.buildText("BANKID", account.bank_id)
        self.buildText("BRANCHID", account.branch_id)
        self.buildText("ACCTID", account.acct_id)
        self.buildText("ACCTTYPE", account.acct_type)
        self.buildText("ACCTKEY", account.acct_key)

    def buildText(self, tag: str, text: Optional[str], skipEmpty: bool = True) -> None:
        if not text and skipEmpty:
            return
        self.tb.start(tag, {})
        self.tb.data(text or "")
        self.tb.end(tag)

    def buildDateTime(
        self,
        tag: str,
        dt: Optional[Union[date, datetime]],
        skipEmpty: bool = True,
        omitEmptyTime=False,
    ) -> None:
        if not dt and skipEmpty:
            return
        if dt is None:
            self.buildText(tag, "", skipEmpty)
        else:
            if not isinstance(dt, datetime):
                # A plain date has neither a time nor a zone.
                dt = datetime.combine(dt, time.min)
            utc_offset = dt.utcoffset()
            # A zone may only follow a full time (fields are omitted from the
            # right), so an aware datetime is never shortened, even when its
            # offset is zero.
            aware = utc_offset is not None

            format = "%Y%m%d"
            if dt.time() != time.min or aware or not omitEmptyTime:
                format += "%H%M%S"
            if dt.microsecond or aware:
                format += f".{(dt.microsecond // 1000):03d}"
            if utc_offset is not None:
                # Whole hours have no decimals: [-5], not [-5.0]
                format += f"[{utc_offset.total_seconds() / 3600:g}]"
            self.buildText(tag, dt.strftime(format))

    def buildAmount(
        self,
        tag: str,
        amount: Optional[Decimal],
        skipEmpty: bool = True,
        precision: Optional[int] = None,
    ) -> None:
        if amount is None and skipEmpty:
            return
        if amount is None:
            self.buildText(tag, "", skipEmpty)
        else:
            if precision is None:
                precision = self.default_float_precision
            if not isinstance(amount, Decimal):
                # Some plugins set a float or an int. str() gives the shortest
                # form of a float, without its binary representation error.
                amount = Decimal(str(amount))
            text = "{0:.{precision}f}".format(amount, precision=precision)
            if amount.is_finite() and Decimal(text) != amount:
                text = self._unrounded(tag, amount, text)
            elif self.exact_amounts and not amount.is_finite():
                raise ValueError("%s %s is not a number" % (tag, amount))
            self.buildText(tag, text)

    def _unrounded(self, tag: str, amount: Decimal, rounded: str) -> str:
        """The text for an amount that rounding to its precision changes."""
        if self.exact_amounts:
            # Rounding changed it, so it has more significant decimals than
            # the precision: trailing zeros can go.
            text = f"{amount:f}".rstrip("0")
            if len(text) > MAX_AMOUNT_LENGTH:
                raise ValueError(
                    "%s %s cannot be written exactly: OFX amounts are at most "
                    "%d characters" % (tag, amount, MAX_AMOUNT_LENGTH)
                )
            return text
        if not self._rounding_reported:
            self._rounding_reported = True
            log.warning(
                "%s %s rounded to %s; set exact_amounts to keep it",
                tag,
                amount,
                rounded,
            )
        return rounded
