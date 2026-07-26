"""
XRPL DEX execution via xrpl-py.
Creates/cancels OfferCreate transactions on the native XRPL order book.
Used as an optional secondary executor (primary = CEX).

Note: This connects to the XRPL network, not MetaMask.
MetaMask integration is for the human oversight UI only (see wallet/xrpl_wallet.py).
"""

import asyncio
from decimal import Decimal
from typing import Optional
import structlog

from xrpl.asyncio.clients import AsyncWebsocketClient
from xrpl.models.transactions import OfferCreate, OfferCancel
from xrpl.models.requests import AccountInfo, AccountOffers
from xrpl.transaction import autofill, sign, submit_and_wait
from xrpl.utils import xrp_to_drops

from wallet.xrpl_wallet import XRPLWallet

log = structlog.get_logger(__name__)


class XRPLExecutor:
    def __init__(self, node_url: str, fallback_url: str, wallet: XRPLWallet):
        self._node_url = node_url
        self._fallback_url = fallback_url
        self._wallet = wallet
        self._client: Optional[AsyncWebsocketClient] = None

    async def connect(self) -> None:
        try:
            self._client = AsyncWebsocketClient(self._node_url)
            await self._client.open()
            log.info("xrpl_connected", node=self._node_url)
        except Exception as e:
            log.warning("xrpl_primary_failed", error=str(e), trying_fallback=self._fallback_url)
            self._client = AsyncWebsocketClient(self._fallback_url)
            await self._client.open()

    async def disconnect(self) -> None:
        if self._client and self._client.is_open():
            await self._client.close()

    async def get_xrp_balance(self) -> float:
        try:
            req = AccountInfo(account=self._wallet.classic_address)
            resp = await self._client.request(req)
            drops = int(resp.result["account_data"]["Balance"])
            return drops / 1_000_000
        except Exception as e:
            log.error("xrp_balance_failed", error=str(e))
            return 0.0

    async def place_offer(
        self,
        taker_pays_xrp: float,
        taker_gets_currency: str,
        taker_gets_amount: str,
        taker_gets_issuer: str,
    ) -> Optional[str]:
        """
        Place a buy offer: pay XRP, receive token.
        taker_pays_xrp: amount of XRP to spend.
        Returns transaction hash on success.
        """
        try:
            xrpl_wallet = self._wallet.get_xrpl_wallet()
            offer = OfferCreate(
                account=xrpl_wallet.classic_address,
                taker_pays=xrp_to_drops(Decimal(str(taker_pays_xrp))),
                taker_gets={
                    "currency": taker_gets_currency,
                    "issuer": taker_gets_issuer,
                    "value": taker_gets_amount,
                },
            )
            filled = await autofill(offer, self._client)
            signed = sign(filled, xrpl_wallet)
            result = await submit_and_wait(signed, self._client)
            tx_hash = result.result.get("hash")
            log.info("offer_placed", hash=tx_hash, xrp=taker_pays_xrp)
            return tx_hash
        except Exception as e:
            log.error("offer_place_failed", error=str(e))
            return None

    async def cancel_offer(self, offer_sequence: int) -> bool:
        try:
            xrpl_wallet = self._wallet.get_xrpl_wallet()
            cancel = OfferCancel(
                account=xrpl_wallet.classic_address,
                offer_sequence=offer_sequence,
            )
            filled = await autofill(cancel, self._client)
            signed = sign(filled, xrpl_wallet)
            await submit_and_wait(signed, self._client)
            log.info("offer_cancelled", sequence=offer_sequence)
            return True
        except Exception as e:
            log.error("offer_cancel_failed", error=str(e))
            return False

    async def get_open_offers(self) -> list:
        try:
            req = AccountOffers(account=self._wallet.classic_address)
            resp = await self._client.request(req)
            return resp.result.get("offers", [])
        except Exception as e:
            log.error("get_offers_failed", error=str(e))
            return []
