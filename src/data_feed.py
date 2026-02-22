"""
Data Feed Module
Provides K-line data, technical indicators, news sentiment, and long/short ratio
"""
import logging
from typing import Dict, Any, List, Optional
from datetime import datetime
import random

logger = logging.getLogger("BybitQuant")


class DataFeed:
    """
    Data feed for market data, indicators, and sentiment.
    Aggregates data from Bybit API and external sources.
    """

    def __init__(self, client, config: Dict[str, Any]):
        self.client = client
        self.config = config.get("data", {})
        self._kline_cache: Dict[str, List[Dict]] = {}

    # ========== K-line Data ==========

    def get_klines(self, symbol: str, refresh: bool = False) -> List[Dict[str, Any]]:
        """
        Get K-line data with caching.
        
        Args:
            symbol: Trading pair symbol
            refresh: Force refresh cache
            
        Returns:
            List of OHLCV dictionaries (oldest first)
        """
        cache_key = f"{symbol}_{self.config.get('kline_interval', '15')}"
        
        if not refresh and cache_key in self._kline_cache:
            return self._kline_cache[cache_key]

        klines = self.client.get_klines(
            symbol=symbol,
            interval=self.config.get("kline_interval", "15"),
            limit=self.config.get("kline_limit", 200)
        )
        
        if klines:
            self._kline_cache[cache_key] = klines
            logger.debug(f"Loaded {len(klines)} klines for {symbol}")
        
        return klines

    def refresh_klines(self, symbol: str):
        """Force refresh kline cache for a symbol."""
        cache_key = f"{symbol}_{self.config.get('kline_interval', '15')}"
        if cache_key in self._kline_cache:
            del self._kline_cache[cache_key]
        self.get_klines(symbol, refresh=True)

    # ========== Technical Indicators ==========

    def calculate_ma(self, klines: List[Dict], period: int = 20) -> Optional[float]:
        """Calculate Moving Average."""
        if len(klines) < period:
            return None
        closes = [k["close"] for k in klines[-period:]]
        return sum(closes) / period

    def calculate_ema(self, klines: List[Dict], period: int = 20) -> Optional[float]:
        """Calculate Exponential Moving Average."""
        if len(klines) < period:
            return None
        
        closes = [k["close"] for k in klines]
        multiplier = 2 / (period + 1)
        ema = sum(closes[:period]) / period
        
        for close in closes[period:]:
            ema = (close - ema) * multiplier + ema
        
        return ema

    def calculate_rsi(self, klines: List[Dict], period: int = 14) -> Optional[float]:
        """Calculate RSI (Relative Strength Index)."""
        if len(klines) < period + 1:
            return None
        
        closes = [k["close"] for k in klines]
        gains = []
        losses = []
        
        for i in range(1, len(closes)):
            diff = closes[i] - closes[i - 1]
            if diff > 0:
                gains.append(diff)
                losses.append(0)
            else:
                gains.append(0)
                losses.append(abs(diff))
        
        if len(gains) < period:
            return None
        
        avg_gain = sum(gains[-period:]) / period
        avg_loss = sum(losses[-period:]) / period
        
        if avg_loss == 0:
            return 100
        
        rs = avg_gain / avg_loss
        rsi = 100 - (100 / (1 + rs))
        
        return rsi

    def calculate_macd(
        self, klines: List[Dict],
        fast_period: int = 12,
        slow_period: int = 26,
        signal_period: int = 9
    ) -> Optional[Dict[str, float]]:
        """
        Calculate MACD indicator.
        
        Returns:
            Dict with macd, signal, and histogram values
        """
        if len(klines) < slow_period + signal_period:
            return None
        
        ema_fast = self.calculate_ema(klines, fast_period)
        ema_slow = self.calculate_ema(klines, slow_period)
        
        if ema_fast is None or ema_slow is None:
            return None
        
        macd_line = ema_fast - ema_slow
        
        # Calculate signal line (EMA of MACD)
        # Simplified: using recent MACD values
        macd_values = []
        for i in range(signal_period):
            idx = len(klines) - signal_period + i
            if idx >= slow_period:
                subset = klines[:idx + 1]
                fast = self.calculate_ema(subset, fast_period)
                slow = self.calculate_ema(subset, slow_period)
                if fast and slow:
                    macd_values.append(fast - slow)
        
        if len(macd_values) < signal_period:
            signal_line = macd_line
        else:
            signal_line = sum(macd_values) / len(macd_values)
        
        histogram = macd_line - signal_line
        
        return {
            "macd": macd_line,
            "signal": signal_line,
            "histogram": histogram,
        }

    def calculate_bollinger_bands(
        self, klines: List[Dict], period: int = 20, std_dev: float = 2.0
    ) -> Optional[Dict[str, float]]:
        """
        Calculate Bollinger Bands.
        
        Returns:
            Dict with upper, middle, lower band values
        """
        if len(klines) < period:
            return None
        
        closes = [k["close"] for k in klines[-period:]]
        middle = sum(closes) / period
        
        variance = sum((c - middle) ** 2 for c in closes) / period
        std = variance ** 0.5
        
        return {
            "upper": middle + (std_dev * std),
            "middle": middle,
            "lower": middle - (std_dev * std),
            "std": std,
        }

    def get_all_indicators(self, symbol: str) -> Dict[str, Any]:
        """
        Calculate all technical indicators for a symbol.
        
        Returns:
            Comprehensive indicator dictionary
        """
        klines = self.get_klines(symbol)
        
        if not klines or len(klines) < 50:
            logger.warning(f"Insufficient kline data for {symbol}")
            return {}

        current_price = klines[-1]["close"]
        
        # Moving Averages
        ma5 = self.calculate_ma(klines, 5)
        ma10 = self.calculate_ma(klines, 10)
        ma20 = self.calculate_ma(klines, 20)
        ma50 = self.calculate_ma(klines, 50)
        ema12 = self.calculate_ema(klines, 12)
        ema26 = self.calculate_ema(klines, 26)

        # RSI
        rsi14 = self.calculate_rsi(klines, 14)

        # MACD
        macd_data = self.calculate_macd(klines)

        # Bollinger Bands
        bb_data = self.calculate_bollinger_bands(klines)

        return {
            "symbol": symbol,
            "timestamp": datetime.now().isoformat(),
            "current_price": current_price,
            "moving_averages": {
                "ma5": ma5,
                "ma10": ma10,
                "ma20": ma20,
                "ma50": ma50,
                "ema12": ema12,
                "ema26": ema26,
            },
            "rsi": {
                "rsi14": rsi14,
            },
            "macd": macd_data,
            "bollinger_bands": bb_data,
            "trend_analysis": {
                "short_term": "bullish" if ma5 and ma5 > ma10 else "bearish",
                "medium_term": "bullish" if ma20 and ma20 > ma50 else "bearish",
            }
        }

    # ========== Long/Short Ratio ==========

    def get_long_short_ratio(self, symbol: str) -> Dict[str, Any]:
        """
        Get long/short position ratio (whale vs retail sentiment).
        
        Note: Bybit public API has limited access to this data.
        Consider using CryptoQuant or alternative data sources.
        """
        # Mock data for demonstration
        # In production, integrate with:
        # - CryptoQuant API
        # - Bybit specific endpoints (if available)
        # - Alternative sentiment APIs
        
        base_ratio = 1.2  # Default: slightly more longs
        fluctuation = random.uniform(-0.4, 0.4)
        ratio = base_ratio + fluctuation

        logger.debug(f"Long/Short Ratio for {symbol}: {ratio:.2f}")
        
        return {
            "symbol": symbol,
            "ratio": ratio,
            "long_percent": ratio / (1 + ratio) * 100,
            "short_percent": 100 - ratio / (1 + ratio) * 100,
            "trend": "bullish" if ratio > 1 else "bearish",
            "whale_sentiment": "long" if ratio > 1.3 else ("short" if ratio < 0.8 else "neutral"),
        }

    # ========== News Sentiment ==========

    def get_news_sentiment(self, symbol: str) -> Dict[str, Any]:
        """
        Get news and social media sentiment.
        
        Returns:
            Sentiment analysis data
        """
        # Mock data for demonstration
        # In production, integrate with:
        # - NewsAPI
        # - CryptoPanic
        # - Twitter API
        # - Reddit API
        
        sentiments = ["positive", "neutral", "negative"]
        weights = [0.35, 0.45, 0.20]  # Slightly bullish bias
        sentiment = random.choices(sentiments, weights=weights)[0]
        
        score_map = {"positive": 1, "neutral": 0, "negative": -1}
        
        logger.debug(f"News Sentiment for {symbol}: {sentiment}")
        
        return {
            "symbol": symbol,
            "sentiment": sentiment,
            "score": score_map[sentiment],
            "confidence": random.uniform(0.6, 0.9),
        }

    # ========== Market Context (Aggregated) ==========

    def get_market_context(self, symbol: str) -> Optional[Dict[str, Any]]:
        """
        Aggregate all market data for AI analysis.
        
        Returns:
            Comprehensive market context dictionary
        """
        klines = self.get_klines(symbol)
        
        if not klines or len(klines) < 10:
            logger.warning(f"Insufficient data for {symbol} market context")
            return None

        indicators = self.get_all_indicators(symbol)
        ls_ratio = self.get_long_short_ratio(symbol)
        news = self.get_news_sentiment(symbol)
        ticker = self.client.get_ticker(symbol)

        latest = klines[-1]
        prev = klines[-2] if len(klines) > 1 else latest
        
        # Calculate price changes
        price_change_1h = ((latest["close"] - prev["close"]) / prev["close"]) * 100 if prev["close"] > 0 else 0
        price_change_24h = ((latest["close"] - klines[-24]["close"]) / klines[-24]["close"]) * 100 if len(klines) > 24 and klines[-24]["close"] > 0 else 0

        context = {
            "symbol": symbol,
            "timestamp": datetime.now().isoformat(),
            
            # Price Data
            "current_price": latest["close"],
            "price_change_1h": price_change_1h,
            "price_change_24h": price_change_24h,
            "volume_24h": ticker.get("volume_24h", 0) if ticker else 0,
            "funding_rate": ticker.get("funding_rate", 0) if ticker else 0,
            
            # Technical Indicators
            "ma5": indicators.get("moving_averages", {}).get("ma5"),
            "ma10": indicators.get("moving_averages", {}).get("ma10"),
            "ma20": indicators.get("moving_averages", {}).get("ma20"),
            "ma50": indicators.get("moving_averages", {}).get("ma50"),
            "rsi14": indicators.get("rsi", {}).get("rsi14"),
            "macd": indicators.get("macd", {}).get("macd") if indicators.get("macd") else None,
            "macd_signal": indicators.get("macd", {}).get("signal") if indicators.get("macd") else None,
            "bb_upper": indicators.get("bollinger_bands", {}).get("upper"),
            "bb_lower": indicators.get("bollinger_bands", {}).get("lower"),
            
            # Sentiment Data
            "ls_ratio": ls_ratio["ratio"],
            "ls_whale_sentiment": ls_ratio["whale_sentiment"],
            "news_sentiment": news["sentiment"],
            "news_score": news["score"],
            
            # Recent Price Action
            "last_5_closes": [k["close"] for k in klines[-5:]],
            "last_10_closes": [k["close"] for k in klines[-10:]],
        }

        return context
