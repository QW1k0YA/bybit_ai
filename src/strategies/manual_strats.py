"""
Manual Trading Strategies
Implements various trading strategies: MA Cross, RSI, MACD, Bollinger Bands, Sentiment
"""
import logging
from typing import Dict, Any, Optional, List

# Handle both relative and absolute imports
try:
    from .base import BaseStrategy, Signal, SignalAction
    from .registry import StrategyRegistry
except ImportError:
    from base import BaseStrategy, Signal, SignalAction
    from registry import StrategyRegistry

logger = logging.getLogger("BybitQuant")


# =============================================================================
# Strategy 1: Moving Average Crossover
# =============================================================================

@StrategyRegistry.register("MA_CROSS")
class MACrossStrategy(BaseStrategy):
    """
    Moving Average Crossover Strategy.
    
    Logic:
    - OPEN_LONG: Fast MA crosses above Slow MA (bullish)
    - OPEN_SHORT: Fast MA crosses below Slow MA (bearish)
    - ADD_LONG/ADD_SHORT: Trend confirmation with price above/below MAs
    - CLOSE_LONG/CLOSE_SHORT: MA crossover against position
    """
    
    name = "MA_CROSS"
    description = "Moving average crossover strategy for trend detection"
    version = "1.0.0"

    def _initialize(self):
        self.fast_period = self.params.get("fast_period", 5)
        self.slow_period = self.params.get("slow_period", 20)
        self.confirmation_period = self.params.get("confirmation_period", 10)

    def generate_signal(self, market_data: Dict[str, Any]) -> Signal:
        klines = market_data.get("klines", [])
        current_price = market_data.get("current_price", 0)
        position = market_data.get("position", {})
        
        if len(klines) < self.slow_period + 5:
            return Signal.hold(self.name, "Insufficient data")

        # Calculate MAs
        def calc_ma(period: int) -> Optional[float]:
            if len(klines) < period:
                return None
            closes = [k["close"] for k in klines[-period:]]
            return sum(closes) / period

        # Current MAs
        fast_ma = calc_ma(self.fast_period)
        slow_ma = calc_ma(self.slow_period)
        
        # Previous MAs (for crossover detection)
        fast_ma_prev = calc_ma(self.fast_period)
        slow_ma_prev = calc_ma(self.slow_period)
        if len(klines) > 1:
            prev_klines = klines[:-1]
            closes_fast = [k["close"] for k in prev_klines[-self.fast_period:]]
            closes_slow = [k["close"] for k in prev_klines[-self.slow_period:]]
            if len(closes_fast) == self.fast_period:
                fast_ma_prev = sum(closes_fast) / self.fast_period
            if len(closes_slow) == self.slow_period:
                slow_ma_prev = sum(closes_slow) / self.slow_period

        if fast_ma is None or slow_ma is None:
            return Signal.hold(self.name, "MA calculation error")

        # Detect crossover
        crossover_bullish = fast_ma_prev <= slow_ma_prev and fast_ma > slow_ma
        crossover_bearish = fast_ma_prev >= slow_ma_prev and fast_ma < slow_ma

        # Check for ADD signal (trend confirmation)
        trend_strength = abs(fast_ma - slow_ma) / slow_ma
        
        if position.get("has_position"):
            if position.get("is_long"):
                # Close if bearish crossover or trend weakening
                if crossover_bearish or (fast_ma < slow_ma and trend_strength < 0.001):
                    return Signal(
                        action=SignalAction.CLOSE_LONG,
                        strategy_name=self.name,
                        confidence=0.8,
                        price=current_price,
                        reason=f"MA bearish crossover - fast:{fast_ma:.2f} slow:{slow_ma:.2f}"
                    )
                # Add if trend strengthening
                elif fast_ma > slow_ma and trend_strength > 0.003:
                    return Signal(
                        action=SignalAction.ADD_LONG,
                        strategy_name=self.name,
                        confidence=0.6,
                        price=current_price,
                        reason=f"MA trend strengthening - diff:{trend_strength:.4f}"
                    )
                    
            elif position.get("is_short"):
                if crossover_bullish or (fast_ma > slow_ma and trend_strength < 0.001):
                    return Signal(
                        action=SignalAction.CLOSE_SHORT,
                        strategy_name=self.name,
                        confidence=0.8,
                        price=current_price,
                        reason=f"MA bullish crossover - fast:{fast_ma:.2f} slow:{slow_ma:.2f}"
                    )
                elif fast_ma < slow_ma and trend_strength > 0.003:
                    return Signal(
                        action=SignalAction.ADD_SHORT,
                        strategy_name=self.name,
                        confidence=0.6,
                        price=current_price,
                        reason=f"MA trend strengthening - diff:{trend_strength:.4f}"
                    )
        
        # New position signals
        if crossover_bullish:
            stop_loss = current_price * 0.98
            take_profit = current_price * 1.03
            return Signal.buy(
                self.name, current_price, confidence=0.75,
                stop_loss=stop_loss, take_profit=take_profit,
                reason=f"MA bullish crossover - fast:{fast_ma:.2f} > slow:{slow_ma:.2f}"
            )
        
        if crossover_bearish:
            stop_loss = current_price * 1.02
            take_profit = current_price * 0.97
            return Signal.sell(
                self.name, current_price, confidence=0.75,
                stop_loss=stop_loss, take_profit=take_profit,
                reason=f"MA bearish crossover - fast:{fast_ma:.2f} < slow:{slow_ma:.2f}"
            )

        return Signal.hold(self.name, f"No crossover - fast:{fast_ma:.2f} slow:{slow_ma:.2f}")


# =============================================================================
# Strategy 2: RSI Mean Reversion
# =============================================================================

@StrategyRegistry.register("RSI_MEAN")
class RSIMeanReversionStrategy(BaseStrategy):
    """
    RSI Mean Reversion Strategy.
    
    Logic:
    - OPEN_LONG: RSI crosses below oversold (oversold bounce)
    - OPEN_SHORT: RSI crosses above overbought (overbought rejection)
    - ADD: RSI confirms extreme levels with momentum
    """
    
    name = "RSI_MEAN"
    description = "RSI-based mean reversion strategy"
    version = "1.0.0"

    def _initialize(self):
        self.rsi_period = self.params.get("rsi_period", 14)
        self.overbought = self.params.get("overbought", 70)
        self.oversold = self.params.get("oversold", 30)
        self.extreme_overbought = self.params.get("extreme_overbought", 80)
        self.extreme_oversold = self.params.get("extreme_oversold", 20)

    def generate_signal(self, market_data: Dict[str, Any]) -> Signal:
        klines = market_data.get("klines", [])
        current_price = market_data.get("current_price", 0)
        position = market_data.get("position", {})
        rsi = market_data.get("rsi14")
        
        if rsi is None and len(klines) >= self.rsi_period + 1:
            # Calculate RSI
            closes = [k["close"] for k in klines]
            gains, losses = [], []
            
            for i in range(1, len(closes)):
                diff = closes[i] - closes[i - 1]
                gains.append(max(0, diff))
                losses.append(max(0, -diff))
            
            if len(gains) >= self.rsi_period:
                avg_gain = sum(gains[-self.rsi_period:]) / self.rsi_period
                avg_loss = sum(losses[-self.rsi_period:]) / self.rsi_period
                rsi = 100 - (100 / (1 + avg_gain / avg_loss)) if avg_loss > 0 else 100

        if rsi is None:
            return Signal.hold(self.name, "RSI calculation error")

        # Check existing position
        if position.get("has_position"):
            if position.get("is_long"):
                # Close on RSI going above overbought
                if rsi > self.overbought:
                    return Signal(
                        action=SignalAction.CLOSE_LONG,
                        strategy_name=self.name,
                        confidence=0.7,
                        price=current_price,
                        reason=f"RSI overbought at {rsi:.1f}"
                    )
                # Add on extreme oversold
                elif rsi < self.extreme_oversold:
                    return Signal(
                        action=SignalAction.ADD_LONG,
                        strategy_name=self.name,
                        confidence=0.65,
                        price=current_price,
                        reason=f"RSI extreme oversold at {rsi:.1f}"
                    )
                    
            elif position.get("is_short"):
                if rsi < self.oversold:
                    return Signal(
                        action=SignalAction.CLOSE_SHORT,
                        strategy_name=self.name,
                        confidence=0.7,
                        price=current_price,
                        reason=f"RSI oversold at {rsi:.1f}"
                    )
                elif rsi > self.extreme_overbought:
                    return Signal(
                        action=SignalAction.ADD_SHORT,
                        strategy_name=self.name,
                        confidence=0.65,
                        price=current_price,
                        reason=f"RSI extreme overbought at {rsi:.1f}"
                    )

        # New position signals
        if rsi < self.oversold:
            confidence = 0.5 + (self.oversold - rsi) / 100
            stop_loss = current_price * 0.97
            take_profit = current_price * 1.04
            return Signal.buy(
                self.name, current_price, confidence=min(confidence, 0.85),
                stop_loss=stop_loss, take_profit=take_profit,
                reason=f"RSI oversold at {rsi:.1f} - expecting bounce"
            )

        if rsi > self.overbought:
            confidence = 0.5 + (rsi - self.overbought) / 100
            stop_loss = current_price * 1.03
            take_profit = current_price * 0.96
            return Signal.sell(
                self.name, current_price, confidence=min(confidence, 0.85),
                stop_loss=stop_loss, take_profit=take_profit,
                reason=f"RSI overbought at {rsi:.1f} - expecting pullback"
            )

        return Signal.hold(self.name, f"RSI neutral at {rsi:.1f}")


# =============================================================================
# Strategy 3: MACD Trend Following
# =============================================================================

@StrategyRegistry.register("MACD_TREND")
class MACDTrendStrategy(BaseStrategy):
    """
    MACD Trend Following Strategy.
    
    Logic:
    - OPEN_LONG: MACD line crosses above signal line (bullish)
    - OPEN_SHORT: MACD line crosses below signal line (bearish)
    - ADD: Histogram increasing in position direction
    """
    
    name = "MACD_TREND"
    description = "MACD-based trend following strategy"
    version = "1.0.0"

    def _initialize(self):
        self.fast_period = self.params.get("fast_period", 12)
        self.slow_period = self.params.get("slow_period", 26)
        self.signal_period = self.params.get("signal_period", 9)

    def _calc_ema(self, prices: List[float], period: int) -> Optional[float]:
        if len(prices) < period:
            return None
        multiplier = 2 / (period + 1)
        ema = sum(prices[:period]) / period
        for price in prices[period:]:
            ema = (price - ema) * multiplier + ema
        return ema

    def generate_signal(self, market_data: Dict[str, Any]) -> Signal:
        klines = market_data.get("klines", [])
        current_price = market_data.get("current_price", 0)
        position = market_data.get("position", {})
        
        if len(klines) < self.slow_period + self.signal_period + 10:
            return Signal.hold(self.name, "Insufficient data")

        closes = [k["close"] for k in klines]
        
        # Calculate MACD
        ema_fast = self._calc_ema(closes, self.fast_period)
        ema_slow = self._calc_ema(closes, self.slow_period)
        
        if ema_fast is None or ema_slow is None:
            return Signal.hold(self.name, "EMA calculation error")
        
        macd_line = ema_fast - ema_slow
        
        # Calculate signal line (EMA of MACD)
        macd_history = []
        for i in range(len(closes) - self.slow_period + 1):
            subset = closes[:self.slow_period + i]
            fast = self._calc_ema(subset, self.fast_period)
            slow = self._calc_ema(subset, self.slow_period)
            if fast and slow:
                macd_history.append(fast - slow)
        
        if len(macd_history) < self.signal_period:
            return Signal.hold(self.name, "Insufficient MACD history")
        
        signal_line = self._calc_ema(macd_history, self.signal_period)
        histogram = macd_line - signal_line
        
        # Previous values for crossover detection
        prev_macd = macd_history[-2] if len(macd_history) >= 2 else macd_line
        prev_signal = macd_history[-2] - histogram if len(macd_history) >= 2 else signal_line
        
        # Detect crossover
        crossover_bullish = prev_macd <= prev_signal and macd_line > signal_line
        crossover_bearish = prev_macd >= prev_signal and macd_line < signal_line

        # Check existing position
        if position.get("has_position"):
            if position.get("is_long"):
                if crossover_bearish or histogram < 0:
                    return Signal(
                        action=SignalAction.CLOSE_LONG,
                        strategy_name=self.name,
                        confidence=0.75,
                        price=current_price,
                        reason=f"MACD bearish - histogram:{histogram:.4f}"
                    )
                elif histogram > 0 and histogram > macd_history[-2] - signal_line:
                    return Signal(
                        action=SignalAction.ADD_LONG,
                        strategy_name=self.name,
                        confidence=0.6,
                        price=current_price,
                        reason=f"MACD histogram increasing: {histogram:.4f}"
                    )
                    
            elif position.get("is_short"):
                if crossover_bullish or histogram > 0:
                    return Signal(
                        action=SignalAction.CLOSE_SHORT,
                        strategy_name=self.name,
                        confidence=0.75,
                        price=current_price,
                        reason=f"MACD bullish - histogram:{histogram:.4f}"
                    )
                elif histogram < 0 and histogram < macd_history[-2] - signal_line:
                    return Signal(
                        action=SignalAction.ADD_SHORT,
                        strategy_name=self.name,
                        confidence=0.6,
                        price=current_price,
                        reason=f"MACD histogram decreasing: {histogram:.4f}"
                    )

        # New position signals
        if crossover_bullish and histogram > 0:
            stop_loss = current_price * 0.98
            take_profit = current_price * 1.03
            return Signal.buy(
                self.name, current_price, confidence=0.7,
                stop_loss=stop_loss, take_profit=take_profit,
                reason=f"MACD bullish crossover - hist:{histogram:.4f}"
            )

        if crossover_bearish and histogram < 0:
            stop_loss = current_price * 1.02
            take_profit = current_price * 0.97
            return Signal.sell(
                self.name, current_price, confidence=0.7,
                stop_loss=stop_loss, take_profit=take_profit,
                reason=f"MACD bearish crossover - hist:{histogram:.4f}"
            )

        return Signal.hold(self.name, f"MACD neutral - macd:{macd_line:.4f} signal:{signal_line:.4f}")


# =============================================================================
# Strategy 4: Bollinger Bands
# =============================================================================

@StrategyRegistry.register("BOLLINGER")
class BollingerBandsStrategy(BaseStrategy):
    """
    Bollinger Bands Strategy.
    
    Logic:
    - OPEN_LONG: Price touches lower band and bounces
    - OPEN_SHORT: Price touches upper band and rejects
    - ADD: Price moving toward opposite band
    """
    
    name = "BOLLINGER"
    description = "Bollinger Bands mean reversion strategy"
    version = "1.0.0"

    def _initialize(self):
        self.period = self.params.get("period", 20)
        self.std_dev = self.params.get("std_dev", 2.0)

    def _calc_bollinger(self, prices: List[float]) -> Optional[Dict[str, float]]:
        if len(prices) < self.period:
            return None
        
        middle = sum(prices[-self.period:]) / self.period
        variance = sum((p - middle) ** 2 for p in prices[-self.period:]) / self.period
        std = variance ** 0.5
        
        return {
            "upper": middle + (self.std_dev * std),
            "middle": middle,
            "lower": middle - (self.std_dev * std),
            "std": std,
            "pct_b": None,  # Will calculate below
        }

    def generate_signal(self, market_data: Dict[str, Any]) -> Signal:
        klines = market_data.get("klines", [])
        current_price = market_data.get("current_price", 0)
        position = market_data.get("position", {})
        
        if len(klines) < self.period + 5:
            return Signal.hold(self.name, "Insufficient data")

        closes = [k["close"] for k in klines]
        bb = self._calc_bollinger(closes)
        
        if bb is None:
            return Signal.hold(self.name, "BB calculation error")

        # Calculate %B (where price is relative to bands)
        bb["pct_b"] = (current_price - bb["lower"]) / (bb["upper"] - bb["lower"])
        
        # Previous %B
        prev_closes = closes[:-1]
        prev_bb = self._calc_bollinger(prev_closes)
        prev_pct_b = 0.5
        if prev_bb:
            prev_close = prev_closes[-1]
            prev_pct_b = (prev_close - prev_bb["lower"]) / (prev_bb["upper"] - prev_bb["lower"])

        # Check existing position
        if position.get("has_position"):
            if position.get("is_long"):
                # Close at upper band or middle
                if bb["pct_b"] > 0.8 or (bb["pct_b"] < 0.5 and prev_pct_b >= 0.5):
                    return Signal(
                        action=SignalAction.CLOSE_LONG,
                        strategy_name=self.name,
                        confidence=0.7,
                        price=current_price,
                        reason=f"BB %B at {bb['pct_b']:.2f}"
                    )
                # Add if bouncing from lower band
                elif bb["pct_b"] < 0.2 and prev_pct_b <= 0.2:
                    return Signal(
                        action=SignalAction.ADD_LONG,
                        strategy_name=self.name,
                        confidence=0.65,
                        price=current_price,
                        reason=f"BB bounce from lower band - %B:{bb['pct_b']:.2f}"
                    )
                    
            elif position.get("is_short"):
                if bb["pct_b"] < 0.2 or (bb["pct_b"] > 0.5 and prev_pct_b <= 0.5):
                    return Signal(
                        action=SignalAction.CLOSE_SHORT,
                        strategy_name=self.name,
                        confidence=0.7,
                        price=current_price,
                        reason=f"BB %B at {bb['pct_b']:.2f}"
                    )
                elif bb["pct_b"] > 0.8 and prev_pct_b >= 0.8:
                    return Signal(
                        action=SignalAction.ADD_SHORT,
                        strategy_name=self.name,
                        confidence=0.65,
                        price=current_price,
                        reason=f"BB rejection at upper band - %B:{bb['pct_b']:.2f}"
                    )

        # New position signals
        # Lower band touch with bounce (bullish)
        if bb["pct_b"] < 0.15 and prev_pct_b <= 0.2:
            stop_loss = bb["lower"] * 0.99
            take_profit = bb["middle"] + (bb["upper"] - bb["middle"]) * 0.5
            return Signal.buy(
                self.name, current_price, confidence=0.7,
                stop_loss=stop_loss, take_profit=take_profit,
                reason=f"BB lower band bounce - %B:{bb['pct_b']:.2f}"
            )

        # Upper band touch with rejection (bearish)
        if bb["pct_b"] > 0.85 and prev_pct_b >= 0.8:
            stop_loss = bb["upper"] * 1.01
            take_profit = bb["middle"] - (bb["middle"] - bb["lower"]) * 0.5
            return Signal.sell(
                self.name, current_price, confidence=0.7,
                stop_loss=stop_loss, take_profit=take_profit,
                reason=f"BB upper band rejection - %B:{bb['pct_b']:.2f}"
            )

        return Signal.hold(self.name, f"BB neutral - %B:{bb['pct_b']:.2f}")


# =============================================================================
# Strategy 5: Sentiment Reversal
# =============================================================================

@StrategyRegistry.register("SENTIMENT_REV")
class SentimentReversalStrategy(BaseStrategy):
    """
    Sentiment Reversal Strategy.
    
    Logic:
    - Contrarian approach: fade extreme sentiment
    - OPEN_LONG: When everyone is bearish (potential bottom)
    - OPEN_SHORT: When everyone is bullish (potential top)
    """
    
    name = "SENTIMENT_REV"
    description = "Contrarian strategy based on market sentiment extremes"
    version = "1.0.0"

    def _initialize(self):
        self.ls_ratio_extreme = self.params.get("ls_ratio_extreme", 1.5)
        self.news_score_weight = self.params.get("news_score_weight", 0.3)

    def generate_signal(self, market_data: Dict[str, Any]) -> Signal:
        current_price = market_data.get("current_price", 0)
        position = market_data.get("position", {})
        
        ls_ratio = market_data.get("ls_ratio", 1.0)
        ls_whale = market_data.get("ls_whale_sentiment", "neutral")
        news_score = market_data.get("news_score", 0)
        news_sentiment = market_data.get("news_sentiment", "neutral")

        # Calculate composite sentiment score (-2 to +2)
        # Positive = bullish crowd, Negative = bearish crowd
        sentiment_score = 0
        
        # Long/Short ratio contribution
        if ls_ratio > self.ls_ratio_extreme:
            sentiment_score += 1.5  # Too many longs (bearish contrarian)
        elif ls_ratio < 1 / self.ls_ratio_extreme:
            sentiment_score -= 1.5  # Too many shorts (bullish contrarian)
        else:
            sentiment_score += (ls_ratio - 1)  # Linear contribution
        
        # Whale sentiment
        if ls_whale == "long":
            sentiment_score += 0.5
        elif ls_whale == "short":
            sentiment_score -= 0.5
        
        # News sentiment (contrarian)
        sentiment_score += news_score * self.news_score_weight

        # Check existing position
        if position.get("has_position"):
            if position.get("is_long"):
                # Close if sentiment becomes too bullish
                if sentiment_score > 1.5:
                    return Signal(
                        action=SignalAction.CLOSE_LONG,
                        strategy_name=self.name,
                        confidence=0.7,
                        price=current_price,
                        reason=f"Sentiment too bullish: {sentiment_score:.2f}"
                    )
                # Add if sentiment extremely bearish
                elif sentiment_score < -1.5:
                    return Signal(
                        action=SignalAction.ADD_LONG,
                        strategy_name=self.name,
                        confidence=0.65,
                        price=current_price,
                        reason=f"Sentiment extremely bearish: {sentiment_score:.2f}"
                    )
                    
            elif position.get("is_short"):
                if sentiment_score < -1.5:
                    return Signal(
                        action=SignalAction.CLOSE_SHORT,
                        strategy_name=self.name,
                        confidence=0.7,
                        price=current_price,
                        reason=f"Sentiment too bearish: {sentiment_score:.2f}"
                    )
                elif sentiment_score > 1.5:
                    return Signal(
                        action=SignalAction.ADD_SHORT,
                        strategy_name=self.name,
                        confidence=0.65,
                        price=current_price,
                        reason=f"Sentiment extremely bullish: {sentiment_score:.2f}"
                    )

        # New position signals (contrarian)
        if sentiment_score > 1.2:
            # Crowd is too bullish - go short
            stop_loss = current_price * 1.025
            take_profit = current_price * 0.97
            return Signal.sell(
                self.name, current_price, confidence=min(0.5 + sentiment_score / 10, 0.8),
                stop_loss=stop_loss, take_profit=take_profit,
                reason=f"Contrarian short - sentiment:{sentiment_score:.2f} (too bullish)"
            )

        if sentiment_score < -1.2:
            # Crowd is too bearish - go long
            stop_loss = current_price * 0.975
            take_profit = current_price * 1.03
            return Signal.buy(
                self.name, current_price, confidence=min(0.5 + abs(sentiment_score) / 10, 0.8),
                stop_loss=stop_loss, take_profit=take_profit,
                reason=f"Contrarian long - sentiment:{sentiment_score:.2f} (too bearish)"
            )

        return Signal.hold(self.name, f"Sentiment neutral: {sentiment_score:.2f}")
