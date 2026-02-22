# Bybit Quantitative Trading System

A professional cryptocurrency quantitative trading system with AI-powered strategy selection, automated execution, and comprehensive risk management.

## Features

- **Automated Trading**: 60-second execution interval (configurable)
- **AI Decision Making**: LLM-powered strategy selection and market analysis
- **Multiple Strategies**: MA Cross, RSI Mean Reversion, MACD Trend, Bollinger Bands, Sentiment Reversal
- **Position Management**: Add, reduce, and close positions with risk control
- **Testnet Support**: Safe testing environment before live trading
- **Comprehensive Logging**: Detailed logs for debugging and analysis
- **Extensible Strategy Framework**: Easy to add new strategies

## Project Structure

```
testdemo002/
├── config.yaml                  # Configuration file
├── prompts/
│   └── ai_system_prompt.txt     # AI system instructions
├── requirements.txt             # Python dependencies
├── logs/                        # Log files directory
└── src/
    ├── __init__.py
    ├── logger.py                # Logging setup
    ├── bybit_client.py          # Bybit API client (pybit)
    ├── data_feed.py             # Market data & indicators
    ├── ai_manager.py            # AI decision core
    ├── position_manager.py      # Position management
    ├── main.py                  # Main entry point
    └── strategies/
        ├── __init__.py
        ├── registry.py          # Strategy registration center
        ├── base.py              # Strategy base class
        └── manual_strats.py     # Manual strategies (MA, RSI, MACD, Bollinger, Sentiment)
```

## Installation

1. **Install dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

2. **Configure the system** (`config.yaml`):
   ```yaml
   bybit:
     testnet: true
     api_key: "YOUR_TESTNET_KEY"
     secret_key: "YOUR_TESTNET_SECRET"
   
   ai:
     enabled: true
     api_key: "YOUR_OPENAI_KEY"
   ```

3. **Run the system**:
   ```bash
   # Run continuously (60s interval)
   python src/main.py
   
   # Run single cycle (for testing)
   python src/main.py --once
   
   # Use custom config
   python src/main.py --config my_config.yaml
   ```

## Configuration

### Trading Settings (`config.yaml`)

| Parameter | Description | Default |
|-----------|-------------|---------|
| `bybit.testnet` | Use testnet | `true` |
| `trading.interval` | Execution interval (seconds) | `60` |
| `trading.symbols` | Trading pairs | `["BTCUSDT", "ETHUSDT"]` |
| `trading.risk_per_trade` | Risk per trade | `0.01` (1%) |
| `trading.max_position_size` | Max position (% of account) | `0.1` (10%) |
| `ai.enabled` | Enable AI decisions | `true` |
| `ai.mode` | `SELECT` or `CONFIG` | `SELECT` |

### Strategies

Enabled strategies in `config.yaml`:

```yaml
strategies:
  enabled:
    - "MA_CROSS"      # Moving Average Crossover
    - "RSI_MEAN"      # RSI Mean Reversion
    - "MACD_TREND"    # MACD Trend Following
    - "BOLLINGER"     # Bollinger Bands
    - "SENTIMENT_REV" # Sentiment Reversal
```

## Strategy Descriptions

| Strategy | Best For | Signal Logic |
|----------|----------|--------------|
| **MA_CROSS** | Trending markets | Fast MA crosses slow MA |
| **RSI_MEAN** | Ranging markets | RSI < 30 (long), RSI > 70 (short) |
| **MACD_TREND** | Momentum markets | MACD crossover |
| **BOLLINGER** | Mean reversion | Price at band extremes |
| **SENTIMENT_REV** | Contrarian plays | Fade extreme sentiment |

## Signal Types

| Signal | Description |
|--------|-------------|
| `OPEN_LONG` | Open new long position |
| `OPEN_SHORT` | Open new short position |
| `ADD_LONG` | Add to existing long (50% of position) |
| `ADD_SHORT` | Add to existing short (50% of position) |
| `REDUCE_LONG` | Reduce long by 50% |
| `REDUCE_SHORT` | Reduce short by 50% |
| `CLOSE_ALL` | Close all positions |
| `HOLD` | No action |

## AI Integration

The AI system:
1. Reads market data (K-lines, indicators, sentiment)
2. Analyzes using the configured LLM (GPT-4 by default)
3. Selects the best strategy for current conditions
4. Outputs JSON decision with signal, confidence, stop loss, take profit

### AI Decision Format

```json
{
    "decision": "SELECT_STRATEGY",
    "strategy_name": "MA_CROSS",
    "signal": "OPEN_LONG",
    "confidence": 0.75,
    "stop_loss": 42000,
    "take_profit": 44500,
    "reason": "MA5 crossed above MA20 with positive momentum"
}
```

## Data Sources

| Data Type | Source | Description |
|-----------|--------|-------------|
| K-lines | Bybit API | OHLCV data |
| Long/Short Ratio | Mock (extendable) | Whale vs retail positioning |
| News Sentiment | Mock (extendable) | News/social media sentiment |

### Adding Real Data Sources

To use real sentiment data, modify `src/data_feed.py`:

```python
def get_news_sentiment(self, symbol: str):
    # Replace with actual API call
    # e.g., NewsAPI, CryptoPanic, Twitter API
    response = requests.get(f"https://newsapi.org/...?apiKey={self.config['news_api_key']}")
    # Process and return sentiment
```

## Adding Custom Strategies

1. Create new strategy class in `src/strategies/manual_strats.py`:

```python
from strategies.base import BaseStrategy, Signal, SignalAction
from strategies.registry import StrategyRegistry

@StrategyRegistry.register("MY_STRATEGY")
class MyStrategy(BaseStrategy):
    name = "MY_STRATEGY"
    description = "My custom strategy"
    
    def generate_signal(self, market_data: Dict[str, Any]) -> Signal:
        # Your logic here
        return Signal.buy(self.name, price, confidence=0.7)
```

2. Add to `config.yaml`:
```yaml
strategies:
  enabled:
    - "MY_STRATEGY"
```

## Logging

Logs are written to:
- Console (if enabled)
- File: `logs/trading.log`

Log format:
```
2024-01-15 10:30:00 - BybitQuant - INFO - [BTCUSDT] OPEN LONG - Size: 0.01 | Price: 43000 | SL: 42000 | TP: 45000
```

## Risk Management

- **Stop Loss**: Automatically set based on strategy or AI recommendation
- **Take Profit**: Automatically set based on strategy or AI recommendation
- **Position Sizing**: Based on `risk_per_trade` and `max_position_size`
- **Leverage**: Configurable per symbol (default 5x)

## Testing

### Single Cycle Test
```bash
python src/main.py --once
```

### Testnet Trading
1. Get testnet API keys from https://testnet.bybit.com
2. Set `testnet: true` in `config.yaml`
3. Run the system

## Safety Notes

⚠️ **Important**:
- Always test on testnet first
- Start with small position sizes
- Monitor the system regularly
- Keep API keys secure (use environment variables in production)
- This software is provided "as is" without warranty

## License

MIT License
