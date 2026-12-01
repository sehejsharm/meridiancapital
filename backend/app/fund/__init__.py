"""Fund accounting: funds, investors' capital accounts, fees, analytics and the investor portal.

A separate subsystem (docs/FUND_ACCOUNTING.md). It reads the equity samples the
trading programs record and never writes anything the trading side reads: no
supervisor, scheduler, program or risk setting is touched from here.
"""
