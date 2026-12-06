"""Statement model"""

from typing import List, Optional
from datetime import datetime
from decimal import Decimal as D
from hashlib import sha1
from pprint import pformat
from math import isclose

from ofxstatement import exceptions

# See section 11.4.4.3 of the OFX spec v2.3
STMTTRN_TRNTYPES = [
    "CREDIT",  # Generic credit
    "DEBIT",  # Generic debit
    "INT",  # Interest earned or paid
    "DIV",  # Dividend
    "FEE",  # FI fee
    "SRVCHG",  # Service charge
    "DEP",  # Deposit
    "ATM",  # ATM debit or credit
    "POS",  # Point of sale debit or credit
    "XFER",  # Transfer
    "CHECK",  # Check
    "PAYMENT",  # Electronic payment
    "CASH",  # Cash withdrawal
    "DIRECTDEP",  # Direct deposit
    "DIRECTDEBIT",  # Merchant initiated debit
    "REPEATPMT",  # Repeating payment/standing order
    "OTHER",  # Other
]

# See section 13.9.2.4.4 of the OFX spec v2.3
INVEST_TRANSACTION_TYPES = [
    "BUYDEBT",
    "BUYMF",
    "BUYSTOCK",
    "INCOME",
    "INVEXPENSE",
    "INVBANKTRAN",
    "SELLDEBT",
    "SELLMF",
    "SELLSTOCK",
    "TRANSFER",
]

# Buy/sell/income types from section 13.9.2.4.2 of the OFX spec v2.3
INVEST_TRANSACTION_BUYTYPES = [
    "BUY",
    "BUYTOCOVER",  # end short sale
]

INVEST_TRANSACTION_SELLTYPES = [
    "SELL",
    "SELLSHORT",  # open short sale
]

INVEST_TRANSACTION_TFERACTION = [
    "IN",
    "OUT",
]
INVEST_TRANSACTION_INCOMETYPES = [
    "CGLONG",
    "CGSHORT",
    "DIV",
    "INTEREST",
    "MISC",
]

ACCOUNT_TYPE = [
    "CHECKING",  # Checking
    "SAVINGS",  # Savings
    "MONEYMRKT",  # Money Market
    "CREDITLINE",  # Line of credit
]

# The account_type of a credit card statement. OFX has no ACCTTYPE for cards
# (they are a separate statement, CCSTMTRS), so it is not in ACCOUNT_TYPE,
# which also validates BankAccount.acct_type.
CREDIT_CARD_ACCOUNT_TYPE = "CREDITCARD"


# Inspired by "How to print instances of a class using print()?"
# on stackoverflow.com
class Printable:
    def __repr__(self) -> str:  # pragma: no cover
        # do not set width to 1 because that makes the output really ugly
        return "<" + type(self).__name__ + "> " + pformat(vars(self), indent=4)


class Statement(Printable):
    """Statement object containing statement items"""

    lines: List["StatementLine"]
    invest_lines: List["InvestStatementLine"]

    currency: Optional[str] = None
    bank_id: Optional[str] = None
    branch_id: Optional[str] = None
    broker_id: Optional[str] = None
    account_id: Optional[str] = None
    # Type of account, must be one of ACCOUNT_TYPE, or CREDIT_CARD_ACCOUNT_TYPE
    # for a credit card statement: written as CCSTMTRS, where the card account
    # is identified by account_id alone (bank_id and branch_id are not written).
    account_type: Optional[str] = None
    # The financial institution, written as FI/ORG and FI/FID in the signon
    # response when fi_org is set. Identifies a card's issuer.
    fi_org: Optional[str] = None
    fi_id: Optional[str] = None

    start_balance: Optional[D] = None
    start_date: Optional[datetime] = None

    end_balance: Optional[D] = None
    end_date: Optional[datetime] = None

    def __init__(
        self,
        bank_id: Optional[str] = None,
        account_id: Optional[str] = None,
        currency: Optional[str] = None,
        account_type: str = "CHECKING",
        branch_id: Optional[str] = None,
    ) -> None:
        self.lines = []
        self.invest_lines = []
        self.bank_id = bank_id
        self.branch_id = branch_id
        self.account_id = account_id
        self.currency = currency
        self.account_type = account_type

    def assert_valid(self) -> None:  # pragma: no cover
        if not (self.start_balance is None or self.end_balance is None):
            total_amount = sum(
                [sl.amount for sl in self.lines if sl.amount is not None], D(0)
            )

            msg = (
                "Start balance ({0}) plus the total amount ({1}) "
                "should be equal to the end balance ({2})".format(
                    self.start_balance, total_amount, self.end_balance
                )
            )
            if not isclose(self.start_balance + total_amount, self.end_balance):
                raise exceptions.ValidationError(msg, self)


class StatementLine(Printable):
    """Statement line data."""

    id: Optional[str]
    # Date transaction was posted to account
    date: Optional[datetime]
    memo: Optional[str]

    # Amount of transaction
    amount: Optional[D]

    # additional fields
    payee: Optional[str]

    # Date user initiated transaction, if known
    date_user: Optional[datetime]

    # Check (or other reference) number
    check_no: Optional[str]

    # Reference number that uniquely identifies the transaction. Can be used in
    # addition to or instead of a check_no
    refnum: Optional[str]

    # Transaction type, must be one of STMTTRN_TRNTYPES
    trntype: Optional[str] = "CHECK"

    # Optional BankAccount instance
    bank_account_to: Optional["BankAccount"] = None

    # Currency this line is expressed in (if different from statement
    # currency). Available since 0.7.2
    currency: Optional["Currency"] = None

    # Original amount and the original (foreign) currency. Available since 0.7.2
    orig_currency: Optional["Currency"] = None

    def __init__(
        self,
        id: Optional[str] = None,
        date: Optional[datetime] = None,
        memo: Optional[str] = None,
        amount: Optional[D] = None,
    ) -> None:
        self.id = id
        self.date = date
        self.memo = memo
        self.amount = amount

        self.date_user = None
        self.payee = None
        self.check_no = None
        self.refnum = None

    def __str__(self) -> str:  # pragma: no cover
        return """
        ID: %s, date: %s, amount: %s, payee: %s
        memo: %s
        check no.: %s
        """ % (
            self.id,
            self.date,
            self.amount,
            self.payee,
            self.memo,
            self.check_no,
        )

    def assert_valid(self) -> None:
        """Ensure that fields have valid values"""
        assert (
            self.trntype in STMTTRN_TRNTYPES
        ), "trntype %s is not valid, must be one of %s" % (
            self.trntype,
            STMTTRN_TRNTYPES,
        )

        if self.bank_account_to:
            self.bank_account_to.assert_valid()

        assert self.id or self.check_no or self.refnum


class Currency(Printable):
    """CURRENCY and ORIGCURRENCY aggregates from OFX

    See section 5.2 from OFX spec version 2.2.
    """

    # ISO-4217 3-letter currency identifier
    symbol: str
    # Ratio of statement currency to `symbol` currency
    rate: Optional[D]

    def __init__(self, symbol: str, rate: Optional[D] = None) -> None:
        self.symbol = symbol
        self.rate = rate


class InvestStatementLine(Printable):
    """Invest statement line data."""

    id: Optional[str]
    # Date transaction was posted to account
    date: Optional[datetime]
    memo: Optional[str]

    # ID or ticker of underlying security
    security_id: Optional[str]
    # Transaction type, must be one of INVEST_TRANSACTION_TYPES
    trntype: Optional[str]
    # More detailed information about transaction, must be one of INVEST_TRANSACTION_TYPES_DETAILED
    trntype_detailed: Optional[str]

    # Amount of transaction
    amount: Optional[D]
    fees: Optional[D] = None
    unit_price: Optional[D] = None  # required for buy/sell transactions
    units: Optional[D] = None  # required for buy/sell transactions

    def __init__(
        self,
        id: Optional[str] = None,
        date: Optional[datetime] = None,
        memo: Optional[str] = None,
        trntype: Optional[str] = None,
        trntype_detailed: Optional[str] = None,
        security_id: Optional[str] = None,
        amount: Optional[D] = None,
    ) -> None:
        self.id = id
        self.date = date
        self.memo = memo
        self.trntype = trntype
        self.trntype_detailed = trntype_detailed
        self.security_id = security_id
        self.amount = amount

    def __str__(self) -> str:
        return """
            ID: %s, date: %s, trntype: %s, trntype_detailed: %s, security_id: %s, units: %s, unit_price: %s, amount: %s, fees: %s
            memo: %s
            """ % (
            self.id,
            self.date,
            self.trntype,
            self.trntype_detailed,
            self.security_id,
            self.units,
            self.unit_price,
            self.amount,
            self.fees,
            self.memo,
        )

    def assert_valid(self) -> None:
        """Ensure that fields have valid values"""
        # Every transaction needs an ID and date
        assert self.id
        assert self.date

        # Each transaction type has slightly different requirements
        if self.trntype == "BUYDEBT":
            self.assert_valid_buydebt()
        if self.trntype == "BUYMF" or self.trntype == "BUYSTOCK":
            self.assert_valid_buystock()
        elif self.trntype == "INCOME":
            self.assert_valid_income()
        elif self.trntype == "INVBANKTRAN":
            self.assert_valid_invbanktran()
        elif self.trntype == "INVEXPENSE":
            self.assert_valid_invexpense()
        elif self.trntype == "SELLDEBT":
            self.assert_valid_selldebt()
        elif self.trntype == "SELLMF" or self.trntype == "SELLSTOCK":
            self.assert_valid_sellstock()
        elif self.trntype == "TRANSFER":
            self.assert_valid_transfer()
        else:
            raise AssertionError(
                "trntype %s is not valid, must be one of %s"
                % (
                    self.trntype,
                    INVEST_TRANSACTION_TYPES,
                )
            )

    def assert_valid_buydebt(self):
        assert (
            self.trntype_detailed is None
        ), f"trntype_detailed '{self.trntype_detailed}' should be empty for {self.trntype}"
        self.assert_valid_invbuy()

    def assert_valid_buystock(self):
        assert (
            self.trntype_detailed in INVEST_TRANSACTION_BUYTYPES
        ), "trntype_detailed %s is not valid, must be one of %s" % (
            self.trntype_detailed,
            INVEST_TRANSACTION_BUYTYPES,
        )
        self.assert_valid_invbuy()

    def assert_valid_income(self):
        assert (
            self.trntype_detailed in INVEST_TRANSACTION_INCOMETYPES
        ), "trntype_detailed %s is not valid, must be one of %s" % (
            self.trntype_detailed,
            INVEST_TRANSACTION_INCOMETYPES,
        )
        assert self.security_id
        assert self.amount

    def assert_valid_invbanktran(self):
        assert (
            self.trntype_detailed in STMTTRN_TRNTYPES
        ), "trntype_detailed %s is not valid for INVBANKTRAN, must be one of %s" % (
            self.trntype_detailed,
            STMTTRN_TRNTYPES,
        )
        assert self.amount

    def assert_valid_invexpense(self):
        assert (
            self.trntype_detailed is None
        ), f"trntype_detailed '{self.trntype_detailed}' should be empty for {self.trntype}"
        assert self.security_id
        assert self.amount

    def assert_valid_selldebt(self):
        assert (
            self.trntype_detailed is None
        ), f"trntype_detailed '{self.trntype_detailed}' should be empty for {self.trntype}"
        self.assert_valid_invsell()

    def assert_valid_sellstock(self):
        assert (
            self.trntype_detailed in INVEST_TRANSACTION_SELLTYPES
        ), "trntype_detailed %s is not valid, must be one of %s" % (
            self.trntype_detailed,
            INVEST_TRANSACTION_SELLTYPES,
        )
        self.assert_valid_invsell()

    def assert_valid_transfer(self):
        assert (
            self.trntype_detailed in INVEST_TRANSACTION_TFERACTION
        ), "trntype_detailed %s is not valid, must be one of %s" % (
            self.trntype_detailed,
            INVEST_TRANSACTION_TFERACTION,
        )
        assert self.security_id
        assert self.units

    def assert_valid_invbuy(self):
        assert self.security_id
        assert self.units
        assert self.unit_price
        assert self.amount

    def assert_valid_invsell(self):
        assert self.security_id
        assert self.units
        assert self.unit_price
        assert self.amount


class BankAccount(Printable):
    """Structure corresponding to BANKACCTTO and BANKACCTFROM elements from OFX

    Open Financial Exchange uses the Banking Account aggregate to identify an
    account at an FI. The aggregate contains enough information to uniquely
    identify an account for the purposes of statement.
    """

    # Routing and transit number
    bank_id: str
    # Bank identifier for international banks
    branch_id: Optional[str] = None
    # Account number
    acct_id: str
    # Type of account, must be one of ACCOUNT_TYPE
    acct_type: str
    # Checksum for international banks
    acct_key: Optional[str] = None

    def __init__(self, bank_id: str, acct_id: str, acct_type: str = "CHECKING") -> None:
        self.bank_id = bank_id
        self.acct_id = acct_id
        self.acct_type = acct_type

        self.branch_id = None
        self.acct_key = None

    def assert_valid(self) -> None:
        assert self.acct_type in ACCOUNT_TYPE, (
            "acct_type must be one of %s" % ACCOUNT_TYPE
        )


def generate_transaction_id(stmt_line: StatementLine) -> str:
    """Generate pseudo-unique id for given statement line.

    This function can be used in statement parsers when real transaction id is
    not available in source statement.
    """
    h = sha1()
    assert stmt_line.date is not None
    h.update(stmt_line.date.strftime("%Y-%m-%d %H:%M:%S").encode("utf8"))
    if stmt_line.memo is not None:
        h.update(stmt_line.memo.encode("utf8"))
    if stmt_line.amount is not None:
        h.update(str(stmt_line.amount).encode("utf8"))
    return h.hexdigest()


def generate_unique_transaction_id(stmt_line: StatementLine, unique_id_set: set) -> str:
    """
    Generate a unique transaction id.

    A bit of background: the problem with these transaction id's is that
    they do do not only have to be unique, they also have to stay the same
    for the same transaction every time you generate the statement.  So
    generating random ids will not work, even though they will be unique,
    GnuCash or beancount will recognize these transaction as "new" if you
    happen to generate and import the same statement twice or import two
    statements with overlapping periods.

    The function generate_transaction_id() is deterministic, but does not
    necessarily generate an unique id.

    Therefore this function improves on it since you can create a
    really unique id by adding an increment to the generated id (a string)
    and keep on incrementing till it succeeds.

    These are the steps:
    1) supply a unique id set you want to use for checking uniqueness
    2) next you generate an initial id by calling
       generate_transaction_id()
    3) assign the initial id to the current id (id)
    4) increment a counter while the current id is a member of the set and
       add the counter to the initial id and assign that to the current id
    5) add the current id to the unique id set
    6) return a list of the current id and the counter (if not 0)

    The counter is returned in order to enable the caller to modify
    its statement line, for example the memo field.
    """
    # Save the initial id
    id = initial_id = generate_transaction_id(stmt_line)
    counter = 0
    while id in unique_id_set:
        counter += 1
        id = initial_id + str(counter)

    unique_id_set.add(id)
    return id + ("" if counter == 0 else "-" + str(counter))


def recalculate_balance(stmt: Statement) -> None:
    """Recalculate statement starting and ending dates and balances.

    When starting balance is not available, it will be assumed to be 0.

    This function can be used in statement parsers when balance information is
    not available in source statement.
    """

    total_amount = sum([sl.amount for sl in stmt.lines if sl.amount is not None], D(0))
    # Dates first: without dated lines this raises before the statement is
    # changed, so it never leaves a made-up balance behind.
    start_date = min(sl.date for sl in stmt.lines if sl.date is not None)
    end_date = max(sl.date for sl in stmt.lines if sl.date is not None)

    stmt.start_balance = stmt.start_balance or D(0)
    stmt.end_balance = stmt.start_balance + total_amount
    stmt.start_date = start_date
    stmt.end_date = end_date
