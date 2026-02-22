"""
Position Manager Module
Handles position management: add, reduce, close positions with risk control
"""
import logging
from typing import Dict, Any, Optional, List
from dataclasses import dataclass

# Handle both relative and absolute imports
try:
    from .bybit_client import BybitClient
    from .strategies.base import Signal, SignalAction
except ImportError:
    from bybit_client import BybitClient
    from strategies.base import Signal, SignalAction

logger = logging.getLogger("BybitQuant")


@dataclass
class PositionInfo:
    """Position information data class."""
    symbol: str
    side: str  # "Buy" (long) or "Sell" (short)
    size: float
    entry_price: float
    current_price: float
    unrealized_pnl: float
    leverage: int
    liquidation_price: float
    
    @property
    def is_long(self) -> bool:
        return self.side == "Buy" and self.size > 0
    
    @property
    def is_short(self) -> bool:
        return self.side == "Sell" and self.size > 0
    
    @property
    def has_position(self) -> bool:
        return self.size > 0
    
    @property
    def position_value(self) -> float:
        return self.size * self.current_price
    
    @property
    def pnl_percentage(self) -> float:
        if self.entry_price == 0:
            return 0
        if self.is_long:
            return (self.current_price - self.entry_price) / self.entry_price * 100
        else:
            return (self.entry_price - self.current_price) / self.entry_price * 100


class PositionManager:
    """
    Manages trading positions with risk control.
    Handles add, reduce, and close operations based on signals.
    """

    def __init__(self, client: BybitClient, config: Dict[str, Any]):
        self.client = client
        self.config = config.get("trading", {})
        self._position_cache: Dict[str, PositionInfo] = {}

    def get_position(self, symbol: str, refresh: bool = True) -> Optional[PositionInfo]:
        """
        Get current position for a symbol.
        
        Args:
            symbol: Trading pair symbol
            refresh: Force refresh from API
            
        Returns:
            PositionInfo or None if no position
        """
        cache_key = symbol
        
        if not refresh and cache_key in self._position_cache:
            return self._position_cache[cache_key]

        pos_data = self.client.get_position(symbol)
        
        if pos_data and pos_data.get("has_position"):
            position = PositionInfo(
                symbol=symbol,
                side=pos_data["side"],
                size=pos_data["size"],
                entry_price=pos_data["entry_price"],
                current_price=pos_data["entry_price"],  # Will be updated
                unrealized_pnl=pos_data["unrealized_pnl"],
                leverage=pos_data["leverage"],
                liquidation_price=pos_data.get("liquidation_price", 0),
            )
        else:
            position = PositionInfo(
                symbol=symbol,
                side="",
                size=0,
                entry_price=0,
                current_price=0,
                unrealized_pnl=0,
                leverage=self.config.get("default_leverage", 5),
                liquidation_price=0,
            )
        
        # Update current price
        ticker = self.client.get_ticker(symbol)
        if ticker:
            position.current_price = ticker["last_price"]
        
        self._position_cache[cache_key] = position
        return position

    def get_all_positions(self) -> List[PositionInfo]:
        """Get all open positions."""
        positions = []
        for symbol in self.config.get("symbols", []):
            pos = self.get_position(symbol, refresh=True)
            if pos and pos.has_position:
                positions.append(pos)
        return positions

    def refresh_all_positions(self):
        """Refresh all position cache."""
        self._position_cache.clear()

    def execute_signal(
        self,
        signal: Signal,
        symbol: str,
        account_balance: float,
    ) -> Dict[str, Any]:
        """
        Execute a trading signal.
        
        Args:
            signal: Trading signal from strategy
            symbol: Trading pair symbol
            account_balance: Current account balance
            
        Returns:
            Execution result dictionary
        """
        position = self.get_position(symbol)
        current_price = signal.price or self.client.get_ticker(symbol)["last_price"]
        
        result = {
            "symbol": symbol,
            "signal_action": signal.action.value,
            "success": False,
            "order_id": None,
            "message": "",
            "position_after": None,
        }

        try:
            if signal.action == SignalAction.HOLD:
                result["success"] = True
                result["message"] = "HOLD - No action taken"
                logger.info(f"[{symbol}] HOLD - {signal.reason}")
                return result

            # ========== OPEN POSITION SIGNALS ==========
            elif signal.action == SignalAction.OPEN_LONG:
                result = self._open_position(
                    symbol, "Buy", signal, account_balance, current_price, result
                )
                
            elif signal.action == SignalAction.OPEN_SHORT:
                result = self._open_position(
                    symbol, "Sell", signal, account_balance, current_price, result
                )

            # ========== ADD TO POSITION SIGNALS ==========
            elif signal.action == SignalAction.ADD_LONG:
                result = self._add_to_position(
                    symbol, "Buy", signal, account_balance, current_price, result
                )
                
            elif signal.action == SignalAction.ADD_SHORT:
                result = self._add_to_position(
                    symbol, "Sell", signal, account_balance, current_price, result
                )

            # ========== REDUCE POSITION SIGNALS ==========
            elif signal.action == SignalAction.REDUCE_LONG:
                result = self._reduce_position(symbol, 0.5, current_price, result)
                
            elif signal.action == SignalAction.REDUCE_SHORT:
                result = self._reduce_position(symbol, 0.5, current_price, result)

            # ========== CLOSE POSITION SIGNALS ==========
            elif signal.action == SignalAction.CLOSE_LONG:
                result = self._close_position(symbol, current_price, result)
                
            elif signal.action == SignalAction.CLOSE_SHORT:
                result = self._close_position(symbol, current_price, result)
                
            elif signal.action == SignalAction.CLOSE_ALL:
                result = self._close_all_positions(current_price, result)

        except Exception as e:
            result["success"] = False
            result["message"] = f"Execution error: {str(e)}"
            logger.error(f"[{symbol}] Signal execution failed: {e}")

        # Update position cache
        self._position_cache[symbol] = self.get_position(symbol, refresh=True)
        result["position_after"] = self._position_cache[symbol]
        
        return result

    def _open_position(
        self,
        symbol: str,
        side: str,
        signal: Signal,
        account_balance: float,
        current_price: float,
        result: Dict,
    ) -> Dict:
        """Open a new position."""
        # Calculate position size
        position_size = self._calculate_position_size(
            signal, account_balance, current_price
        )

        if position_size <= 0:
            result["message"] = "Invalid position size"
            return result

        # For hedge mode: do NOT specify positionIdx when opening new position
        # Bybit will automatically create the position on the correct side
        # positionIdx is only needed when you have existing positions in hedge mode

        # Place order
        order_result = self.client.place_order(
            symbol=symbol,
            side=side,
            order_type="Market",
            qty=str(position_size),
            stop_loss=str(signal.stop_loss) if signal.stop_loss else None,
            take_profit=str(signal.take_profit) if signal.take_profit else None,
        )

        if order_result:
            result["success"] = True
            result["order_id"] = order_result["order_id"]
            result["message"] = f"Opened {side} {position_size} {symbol} @ {current_price}"
            logger.info(
                f"[{symbol}] OPEN {side.upper()} - Size: {position_size} | "
                f"Price: {current_price} | SL: {signal.stop_loss} | TP: {signal.take_profit} | "
                f"Reason: {signal.reason}"
            )
        else:
            result["message"] = "Order failed"

        return result

    def _add_to_position(
        self,
        symbol: str,
        side: str,
        signal: Signal,
        account_balance: float,
        current_price: float,
        result: Dict,
    ) -> Dict:
        """Add to existing position."""
        position = self.get_position(symbol)

        if not position or not position.has_position:
            result["message"] = "No existing position to add to"
            return result

        # Add 50% of original position size
        add_size = position.size * 0.5

        # For hedge mode: specify positionIdx to add to the correct side
        position_idx = 1 if side == "Buy" else 2

        order_result = self.client.place_order(
            symbol=symbol,
            side=side,
            order_type="Market",
            qty=str(add_size),
            position_idx=position_idx,
        )

        if order_result:
            result["success"] = True
            result["order_id"] = order_result["order_id"]
            result["message"] = f"Added {add_size} to {side} position"
            logger.info(
                f"[{symbol}] ADD {side.upper()} - Add Size: {add_size} | "
                f"Price: {current_price} | Reason: {signal.reason}"
            )
        else:
            result["message"] = "Add order failed"

        return result

    def _reduce_position(
        self,
        symbol: str,
        reduce_pct: float,
        current_price: float,
        result: Dict,
    ) -> Dict:
        """Reduce position by percentage."""
        position = self.get_position(symbol)

        if not position or not position.has_position:
            result["message"] = "No position to reduce"
            return result

        reduce_size = position.size * reduce_pct
        opposite_side = "Sell" if position.is_long else "Buy"
        
        # For hedge mode: positionIdx matches the position side being reduced
        # (we're closing part of the existing position)
        position_idx = 1 if position.is_long else 2

        order_result = self.client.place_order(
            symbol=symbol,
            side=opposite_side,
            order_type="Market",
            qty=str(reduce_size),
            position_idx=position_idx,
        )

        if order_result:
            result["success"] = True
            result["order_id"] = order_result["order_id"]
            result["message"] = f"Reduced {reduce_pct*100}% of position"
            logger.info(
                f"[{symbol}] REDUCE - Size: {reduce_size} | "
                f"Price: {current_price}"
            )
        else:
            result["message"] = "Reduce order failed"

        return result

    def _close_position(
        self,
        symbol: str,
        current_price: float,
        result: Dict,
    ) -> Dict:
        """Close all positions for a symbol."""
        position = self.get_position(symbol)

        if not position or not position.has_position:
            result["success"] = True
            result["message"] = "No position to close"
            return result

        opposite_side = "Sell" if position.is_long else "Buy"
        
        # For hedge mode: positionIdx matches the position side being closed
        position_idx = 1 if position.is_long else 2

        order_result = self.client.place_order(
            symbol=symbol,
            side=opposite_side,
            order_type="Market",
            qty=str(position.size),
            position_idx=position_idx,
        )

        if order_result:
            result["success"] = True
            result["order_id"] = order_result["order_id"]
            pnl = position.unrealized_pnl
            result["message"] = f"Closed position - PnL: {pnl:.2f} USDT"
            logger.info(
                f"[{symbol}] CLOSE {position.side.upper()} - Size: {position.size} | "
                f"Entry: {position.entry_price} | Current: {current_price} | "
                f"PnL: {pnl:.2f} USDT ({position.pnl_percentage:.2f}%)"
            )
        else:
            result["message"] = "Close order failed"
            
        return result

    def _close_all_positions(
        self,
        current_price: float,
        result: Dict,
    ) -> Dict:
        """Close all open positions."""
        positions = self.get_all_positions()
        
        if not positions:
            result["success"] = True
            result["message"] = "No positions to close"
            return result

        total_pnl = 0
        closed_count = 0
        
        for pos in positions:
            close_result = self._close_position(pos.symbol, current_price, {"success": False, "order_id": None, "message": ""})
            if close_result["success"]:
                closed_count += 1
                total_pnl += pos.unrealized_pnl

        result["success"] = closed_count == len(positions)
        result["message"] = f"Closed {closed_count}/{len(positions)} positions - Total PnL: {total_pnl:.2f} USDT"
        logger.info(f"[CLOSE ALL] Closed {closed_count} positions - Total PnL: {total_pnl:.2f} USDT")
        
        return result

    def _calculate_position_size(
        self,
        signal: Signal,
        account_balance: float,
        current_price: float,
    ) -> float:
        """
        Calculate position size based on risk parameters.
        
        Args:
            signal: Trading signal
            account_balance: Account balance in USDT
            current_price: Current market price
            
        Returns:
            Position size in base currency
        """
        risk_per_trade = self.config.get("risk_per_trade", 0.02)
        max_position_size = self.config.get("max_position_size", 0.1)
        
        # Use signal's position size if provided
        if signal.position_size_pct:
            pct = min(signal.position_size_pct, max_position_size)
            return (account_balance * pct) / current_price

        # Calculate based on risk
        if signal.stop_loss and current_price:
            risk_amount = account_balance * risk_per_trade
            price_diff = abs(current_price - signal.stop_loss)
            
            if price_diff > 0:
                position_size = risk_amount / price_diff
                # Cap at max position size
                max_size = (account_balance * max_position_size) / current_price
                return min(position_size, max_size)

        # Default: use fixed percentage of account
        return (account_balance * max_position_size) / current_price

    def get_total_unrealized_pnl(self) -> float:
        """Get total unrealized PnL across all positions."""
        positions = self.get_all_positions()
        return sum(pos.unrealized_pnl for pos in positions)

    def get_position_summary(self) -> Dict[str, Any]:
        """Get summary of all positions."""
        positions = self.get_all_positions()
        
        total_value = sum(pos.position_value for pos in positions)
        total_pnl = sum(pos.unrealized_pnl for pos in positions)
        total_pnl_pct = 0
        
        if positions:
            avg_pnl_pct = sum(pos.pnl_percentage for pos in positions) / len(positions)
            total_pnl_pct = avg_pnl_pct

        return {
            "total_positions": len(positions),
            "total_value": total_value,
            "total_unrealized_pnl": total_pnl,
            "total_pnl_percentage": total_pnl_pct,
            "positions": [
                {
                    "symbol": pos.symbol,
                    "side": pos.side,
                    "size": pos.size,
                    "entry_price": pos.entry_price,
                    "current_price": pos.current_price,
                    "pnl": pos.unrealized_pnl,
                    "pnl_pct": pos.pnl_percentage,
                }
                for pos in positions
            ],
        }
