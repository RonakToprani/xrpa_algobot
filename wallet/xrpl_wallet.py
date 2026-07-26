"""
XRPL wallet management for the trading bot.

IMPORTANT — MetaMask integration note:
  MetaMask is a browser wallet and CANNOT sign transactions autonomously.
  It is unsuitable for a trading bot's signing loop.

  Recommended architecture:
  - BOT signing: xrpl-py keypair stored encrypted in .keystore/ (this module).
  - HUMAN oversight: MetaMask with XRPL Snap (npm:xrpl-snap by Peersyst) —
    install from https://snaps.metamask.io/snap/npm/xrpl-snap/ for balance
    checks and manual operations from a browser.
  - COLD storage: Ledger Nano with XRPL app, or paper wallet.

  The bot's hot wallet should hold <= 500 XRP (circuit breaker for blast radius).
"""

import structlog
from xrpl.wallet import Wallet as XRPLNativeWallet
from xrpl.core import keypairs

from wallet.keystore import save_seed, load_seed

log = structlog.get_logger(__name__)


class XRPLWallet:
    def __init__(self):
        self._wallet: XRPLNativeWallet | None = None

    @classmethod
    def generate_new(cls, keystore_path: str, passphrase: str) -> "XRPLWallet":
        """
        Generate a fresh XRPL keypair, encrypt it, and save to disk.
        Call once; store the seed on paper as backup.
        """
        w = cls()
        native = XRPLNativeWallet.create()
        log.warning(
            "new_wallet_generated",
            address=native.classic_address,
            note="WRITE DOWN YOUR SEED OFFLINE. DO NOT STORE IN CODE OR GIT.",
        )
        save_seed(native.seed, keystore_path, passphrase)
        w._wallet = native
        return w

    @classmethod
    def load_from_keystore(cls, keystore_path: str, passphrase: str) -> "XRPLWallet":
        """Decrypt and load wallet from encrypted keystore. Called at bot startup."""
        w = cls()
        seed = load_seed(keystore_path, passphrase)
        w._wallet = XRPLNativeWallet.from_seed(seed)
        del seed  # clear from scope immediately
        log.info("wallet_loaded", address=w._wallet.classic_address)
        return w

    @property
    def classic_address(self) -> str:
        assert self._wallet, "Wallet not loaded"
        return self._wallet.classic_address

    def get_xrpl_wallet(self) -> XRPLNativeWallet:
        assert self._wallet, "Wallet not loaded"
        return self._wallet

    def sign_transaction(self, tx_dict: dict) -> dict:
        """Low-level: sign a prepared transaction dict and return signed dict."""
        from xrpl.core.keypairs import sign as xrpl_sign
        from xrpl.core.binarycodec import encode
        assert self._wallet
        tx_blob = encode(tx_dict)
        sig = xrpl_sign(bytes.fromhex(tx_blob), self._wallet.private_key)
        tx_dict["TxnSignature"] = sig
        return tx_dict
