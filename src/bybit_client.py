"""
Bybit API Client using pybit library
Provides unified interface for market data and trading operations
"""
import logging
from typing import Optional, Dict, Any, List
from pybit.unified_trading import HTTP

logger = logging.getLogger("BybitQuant")


class BybitClient:
    """Bybit API client for trading execution."""

    def __init__(self, api_key: str, api_secret: str, testnet: bool = True, category: str = "linear"):
        self.api_key = api_key
        self.api_secret = api_secret
        self.testnet = testnet
        self.category = category

        # Initialize pybit HTTP session with proper testnet configuration
        self.session = HTTP(
            testnet=testnet,
            api_key=api_key,
            api_secret=api_secret,
        )
        
        # Log API key info (first/last 4 chars for verification)
        key_preview = f"{api_key[:4]}...{api_key[-4:]}" if len(api_key) >= 8 else "***"
        logger.info(f"BybitClient initialized (testnet={testnet}, category={category}, api_key={key_preview})")

    # ========== Market Data ==========
    
    def get_ticker(self, symbol: str) -> Optional[Dict[str, Any]]:
        """Get latest ticker data."""
        try:
            resp = self.session.get_tickers(category=self.category, symbol=symbol)
            if resp.get("retCode") == 0:
                data = resp["result"]["list"][0]
                return {
                    "symbol": data["symbol"],
                    "last_price": float(data["lastPrice"]),
                    "bid_price": float(data["bid1Price"]),
                    "ask_price": float(data["ask1Price"]),
                    "volume_24h": float(data["volume24h"]),
                    "turnover_24h": float(data["turnover24h"]),
                    "funding_rate": float(data.get("fundingRate", 0)),
                }
        except Exception as e:
            logger.error(f"Get ticker error for {symbol}: {e}")
        return None

    def get_klines(self, symbol: str, interval: str = "15", limit: int = 200) -> List[Dict[str, Any]]:
        """
        Get K-line (candlestick) data.
        
        Args:
            symbol: Trading pair (e.g., "BTCUSDT")
            interval: K-line interval (1,3,5,15,30,60,120,240,360,720,D,W,M)
            limit: Number of candles (max 200)
            
        Returns:
            List of OHLCV dictionaries sorted by time (oldest first)
        """
        try:
            resp = self.session.get_kline(
                category=self.category,
                symbol=symbol,
                interval=interval,
                limit=limit
            )
            if resp.get("retCode") == 0:
                data = resp["result"]["list"]
                # Reverse to get oldest first
                data.reverse()
                return [{
                    "timestamp": int(d[0]),
                    "open": float(d[1]),
                    "high": float(d[2]),
                    "low": float(d[3]),
                    "close": float(d[4]),
                    "volume": float(d[5]),
                    "turnover": float(d[6]),
                } for d in data]
        except Exception as e:
            logger.error(f"Get klines error for {symbol}: {e}")
        return []

    # ========== Trading Operations ==========

    def _format_qty(self, symbol: str, qty: float, price: float = 0) -> str:
        """Format quantity according to symbol's precision requirements."""
        # Bybit precision rules for USDT perpetual contracts
        # Also enforce minimum order sizes (Bybit min order value is typically 5-10 USDT)
        if "BTC" in symbol:
            # BTC: 0.001 precision, min order ~0.001
            return f"{max(0.001, qty):.3f}"
        elif "ETH" in symbol:
            # ETH: 0.01 precision (not 0.001!), min order ~0.01
            return f"{max(0.01, qty):.2f}"
        else:
            # Default: 0.01 precision, min order ~0.01
            return f"{max(0.01, qty):.2f}"

    def place_order(
        self,
        symbol: str,
        side: str,
        order_type: str,
        qty: str,
        price: Optional[str] = None,
        leverage: Optional[int] = None,
        stop_loss: Optional[str] = None,
        take_profit: Optional[str] = None,
        position_idx: Optional[int] = None,
    ) -> Optional[Dict[str, Any]]:
        """
        Place a trading order.

        Args:
            symbol: Trading pair
            side: "Buy" or "Sell"
            order_type: "Market" or "Limit"
            qty: Order quantity
            price: Limit price (required for Limit orders)
            leverage: Position leverage (1-100)
            stop_loss: Stop loss price
            take_profit: Take profit price
            position_idx: Position index (0: one-way, 1: long hedge, 2: short hedge)

        Returns:
            Order response data or None on failure
        """
        try:
            # Format quantity with proper precision
            formatted_qty = self._format_qty(symbol, float(qty))
            
            params = {
                "category": self.category,
                "symbol": symbol,
                "side": side,
                "orderType": order_type,
                "qty": formatted_qty,
            }
            
            # Only include positionIdx if specified (let API default otherwise)
            if position_idx is not None:
                params["positionIdx"] = position_idx
            
            if order_type.lower() == "limit" and price:
                params["price"] = str(price)
            
            if stop_loss:
                params["stopLoss"] = str(stop_loss)
            if take_profit:
                params["takeProfit"] = str(take_profit)
            
            resp = self.session.place_order(**params)

            if resp.get("retCode") == 0:
                result = resp.get("result", {})
                logger.info(f"Order placed: {side} {formatted_qty} {symbol} @ {price or 'MARKET'}")
                return {
                    "order_id": result.get("orderId", ""),
                    "order_price": result.get("avgPrice", price or "0"),
                    "exec_time": result.get("execTime", ""),
                }
            else:
                logger.error(f"Order failed: {resp.get('retMsg')}")
                return None
                
        except Exception as e:
            logger.error(f"Place order error: {e}")
            return None

    def cancel_order(self, symbol: str, order_id: str) -> bool:
        """Cancel an existing order."""
        try:
            resp = self.session.cancel_order(
                category=self.category,
                symbol=symbol,
                orderId=order_id
            )
            if resp.get("retCode") == 0:
                logger.info(f"Order cancelled: {order_id}")
                return True
        except Exception as e:
            logger.error(f"Cancel order error: {e}")
        return False

    def get_position(self, symbol: str) -> Optional[Dict[str, Any]]:
        """Get current position for a symbol."""
        try:
            resp = self.session.get_positions(
                category=self.category,
                symbol=symbol
            )
            if resp.get("retCode") == 0:
                data = resp["result"]["list"]
                for pos in data:
                    if pos["symbol"] == symbol:
                        # Safe parsing with default values for empty strings
                        size_str = pos.get("size", "0")
                        size = float(size_str) if size_str else 0
                        
                        avg_price_str = pos.get("avgPrice", "0")
                        entry_price = float(avg_price_str) if avg_price_str else 0
                        
                        pnl_str = pos.get("unrealisedPnl", "0")
                        unrealized_pnl = float(pnl_str) if pnl_str else 0
                        
                        liq_price_str = pos.get("liqPrice", "0")
                        liq_price = float(liq_price_str) if liq_price_str else 0
                        
                        leverage_str = pos.get("leverage", "1")
                        leverage = int(float(leverage_str)) if leverage_str else 1
                        
                        side = pos.get("side", "")
                        
                        return {
                            "symbol": symbol,
                            "side": side,
                            "size": size,
                            "entry_price": entry_price,
                            "current_price": entry_price,  # Will be updated later
                            "unrealized_pnl": unrealized_pnl,
                            "leverage": leverage,
                            "liquidation_price": liq_price,
                            "is_long": side == "Buy" and size > 0,
                            "is_short": side == "Sell" and size > 0,
                            "has_position": size > 0,
                        }
        except Exception as e:
            logger.error(f"Get position error for {symbol}: {e}")
        return None

    def get_all_positions(self) -> List[Dict[str, Any]]:
        """Get all open positions."""
        try:
            resp = self.session.get_positions(category=self.category)
            if resp.get("retCode") == 0:
                positions = []
                for pos in resp["result"]["list"]:
                    size = float(pos["size"])
                    if size > 0:
                        positions.append({
                            "symbol": pos["symbol"],
                            "side": pos["side"],
                            "size": size,
                            "entry_price": float(pos["avgPrice"]),
                            "unrealized_pnl": float(pos["unrealisedPnl"]),
                            "leverage": int(pos["leverage"]),
                        })
                return positions
        except Exception as e:
            logger.error(f"Get all positions error: {e}")
        return []

    def set_leverage(self, symbol: str, leverage: int) -> bool:
        """Set leverage for a position."""
        try:
            resp = self.session.set_leverage(
                category=self.category,
                symbol=symbol,
                buyLeverage=str(leverage),
                sellLeverage=str(leverage)
            )
            if resp.get("retCode") == 0:
                logger.info(f"Leverage set to {leverage}x for {symbol}")
                return True
        except Exception as e:
            logger.error(f"Set leverage error: {e}")
        return False

    def close_position(self, symbol: str) -> Optional[Dict[str, Any]]:
        """Close all positions for a symbol using market order."""
        position = self.get_position(symbol)
        if not position or not position["has_position"]:
            logger.info(f"No position to close for {symbol}")
            return None
        
        # Opposite side to close
        side = "Sell" if position["is_long"] else "Buy"
        
        return self.place_order(
            symbol=symbol,
            side=side,
            order_type="Market",
            qty=str(position["size"]),
        )

    def get_wallet_balance(self) -> Optional[Dict[str, Any]]:
        """Get wallet balance."""
        try:
            resp = self.session.get_wallet_balance(accountType="UNIFIED")
            if resp.get("retCode") == 0:
                result_list = resp["result"]["list"]
                if not result_list:
                    return None
                coin_list = result_list[0].get("coin", [])
                if not coin_list:
                    return None
                data = coin_list[0]
                
                # Safe parsing with default values
                available_str = data.get("availableToWithdraw", "0")
                equity_str = data.get("equity", "0")
                usd_value_str = data.get("usdValue", "0")
                
                return {
                    "coin": data.get("coin", "USDT"),
                    "available": float(available_str) if available_str else 0,
                    "equity": float(equity_str) if equity_str else 0,
                    "usd_value": float(usd_value_str) if usd_value_str else 0,
                }
        except Exception as e:
            logger.error(f"Get wallet balance error: {e}")
        return None
