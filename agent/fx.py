"""Currency conversion: values any quote currency (USDT, USDC, BTC, ETH, EUR, TRY...) in the
account currency, using exchange prices. Fiat currencies the exchange doesn't list (for
example PKR) can be shown using rates you put in config["fx_rates"]."""

STABLES = {"USDT", "USDC", "FDUSD", "TUSD", "DAI", "USDP", "BUSD", "USD"}


class Converter:
    def __init__(self, account="USDT", prices=None, manual_rates=None):
        self.account = account
        self.prices = dict(prices or {})        # "BASE/QUOTE" -> last price
        self.manual = dict(manual_rates or {})  # "PKR" -> PKR per 1 account unit

    def update(self, prices):
        self.prices.update(prices)

    def _direct(self, a, b):
        if a == b:
            return 1.0
        p = self.prices.get(f"{a}/{b}")
        if p:
            return float(p)
        p = self.prices.get(f"{b}/{a}")
        if p:
            return 1.0 / float(p)
        if a in STABLES and b in STABLES:
            return 1.0  # stablecoins treated as 1:1 when no direct price exists
        return None

    def rate(self, ccy, to=None):
        """How many units of `to` (default: account currency) one unit of `ccy` is worth."""
        to = to or self.account
        r = self._direct(ccy, to)
        if r is not None:
            return r
        for bridge in ["USDT", "USDC", "BTC", "ETH", "USD"]:
            a, b = self._direct(ccy, bridge), self._direct(bridge, to)
            if a is not None and b is not None:
                return a * b
        raise KeyError(f"no price path from {ccy} to {to}")

    def display(self, amount_account):
        """Account-currency amount in every currency listed in manual rates."""
        return {k: round(amount_account * v, 2) for k, v in self.manual.items()}
