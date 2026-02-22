"""
Main Entry Point - Bybit Quantitative Trading System

Features:
- Automated trading with 60-second execution interval
- Multiple strategy support with AI selection
- Position management (add/reduce/close)
- Comprehensive logging
- Testnet support for testing
"""
import sys
import time
import signal
import logging
import yaml
from pathlib import Path
from datetime import datetime
from typing import Dict, Any, Optional

# Add parent directory to path for proper imports
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))
sys.path.insert(0, str(Path(__file__).parent))

# Import from src directory
from logger import setup_logger
from bybit_client import BybitClient
from data_feed import DataFeed
from ai_manager import AIManager
from position_manager import PositionManager
from strategies.registry import StrategyRegistry
from strategies.base import Signal, SignalAction
from strategies.manual_strats import *  # Register all strategies


class TradingSystem:
    """
    Main trading system orchestrator.
    
    Coordinates all components:
    - Data collection
    - Strategy execution
    - AI decision making
    - Position management
    """

    def __init__(self, config_path: str = "config.yaml"):
        """Initialize trading system."""
        self.config = self._load_config(config_path)
        self.running = False
        self.last_execution = 0
        
        # Setup logging
        self.logger = setup_logger(
            name="BybitQuant",
            log_file=self.config.get("logging", {}).get("file", "logs/trading.log"),
            level=self.config.get("logging", {}).get("level", "INFO"),
        )
        
        # Initialize components
        self._init_components()
        
        self.logger.info("=" * 60)
        self.logger.info("Bybit Quantitative Trading System Initialized")
        self.logger.info("=" * 60)

    def _load_config(self, config_path: str) -> Dict[str, Any]:
        """Load configuration from YAML file."""
        path = Path(config_path)
        if not path.exists():
            # Try relative to this file
            path = Path(__file__).parent.parent / config_path
        
        if not path.exists():
            raise FileNotFoundError(f"Config file not found: {config_path}")
        
        with open(path, "r", encoding="utf-8") as f:
            config = yaml.safe_load(f)
        
        return config

    def _init_components(self):
        """Initialize all system components."""
        bybit_config = self.config.get("bybit", {})

        # Bybit Client
        self.client = BybitClient(
            api_key=bybit_config.get("api_key", ""),
            api_secret=bybit_config.get("secret_key", ""),
            testnet=bybit_config.get("testnet", True),
            category=bybit_config.get("category", "linear"),
        )

        # Test API connection
        self._test_api_connection()

        # Data Feed
        self.data_feed = DataFeed(self.client, self.config)

        # Position Manager
        self.position_manager = PositionManager(self.client, self.config)

        # Strategy Registry
        self.strategy_registry = StrategyRegistry()

        # AI Manager
        self.ai_manager = AIManager(self.config, self.strategy_registry)

        self.logger.info("All components initialized")

    def _test_api_connection(self):
        """Test API connection by fetching ticker data."""
        import time
        
        self.logger.info("Testing API connection...")
        time.sleep(0.5)  # Small delay to ensure session is ready
        
        test_symbol = "BTCUSDT"
        try:
            # Test public API (no auth required)
            ticker = self.client.get_ticker(test_symbol)
            if ticker:
                self.logger.info(f"[OK] API connection successful! BTCUSDT last price: {ticker['last_price']}")
            else:
                self.logger.warning("[WARN] API ticker request returned None")
        except Exception as e:
            self.logger.error(f"[ERROR] API connection test failed: {e}")

    def _get_enabled_strategies(self) -> list:
        """Get list of enabled strategies from config."""
        enabled = self.config.get("strategies", {}).get("enabled", [])
        if not enabled:
            # Default to all registered strategies
            return self.strategy_registry.list_all()
        return enabled

    def _run_strategies(self, symbol: str, market_data: Dict[str, Any]) -> Optional[Signal]:
        """
        Run all enabled strategies and return the best signal.
        
        Args:
            symbol: Trading pair symbol
            market_data: Market data for the symbol
            
        Returns:
            Best signal from strategies or None
        """
        enabled_strategies = self._get_enabled_strategies()
        signals = []
        
        for strat_name in enabled_strategies:
            strategy = self.strategy_registry.create(strat_name)
            if strategy is None:
                continue
            
            # Add strategy params from config
            strat_params = self.config.get("strategies", {}).get("params", {}).get(strat_name, {})
            if strat_params:
                strategy.params.update(strat_params)
            
            try:
                signal = strategy.generate_signal(market_data)
                if signal and signal.action != SignalAction.HOLD:
                    signals.append(signal)
                    self.logger.debug(
                        f"[{symbol}] {strat_name} -> {signal.action.value} "
                        f"(confidence: {signal.confidence:.2f})"
                    )
            except Exception as e:
                self.logger.error(f"[{symbol}] Strategy {strat_name} error: {e}")

        if not signals:
            return None
        
        # Return signal with highest confidence
        best_signal = max(signals, key=lambda s: s.confidence)
        return best_signal

    def _execute_trading_cycle(self):
        """Execute one complete trading cycle."""
        self.logger.info("\n" + "=" * 40)
        self.logger.info(f"Trading Cycle: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        self.logger.info("=" * 40)

        symbols = self.config.get("trading", {}).get("symbols", [])
        trading_config = self.config.get("trading", {})
        
        # Get account balance
        balance_info = self.client.get_wallet_balance()
        account_balance = balance_info.get("usd_value", 10000) if balance_info else 10000
        self.logger.info(f"Account Balance: ${account_balance:,.2f} USDT")

        # Get all positions summary
        pos_summary = self.position_manager.get_position_summary()
        if pos_summary["total_positions"] > 0:
            self.logger.info(
                f"Open Positions: {pos_summary['total_positions']} | "
                f"Total PnL: ${pos_summary['total_unrealized_pnl']:.2f} "
                f"({pos_summary['total_pnl_percentage']:.2f}%)"
            )

        # Process each symbol
        for symbol in symbols:
            self.logger.info(f"\n--- Processing {symbol} ---")
            
            try:
                # 1. Get market data
                market_context = self.data_feed.get_market_context(symbol)
                if market_context is None:
                    self.logger.warning(f"No market data for {symbol}, skipping")
                    continue

                # 2. Get current position
                position = self.position_manager.get_position(symbol)
                position_data = None
                if position and position.has_position:
                    # Calculate PnL percentage
                    pnl_pct = 0
                    if position.entry_price > 0:
                        if position.side == "Buy":
                            pnl_pct = ((position.current_price - position.entry_price) / position.entry_price) * 100
                        else:
                            pnl_pct = ((position.entry_price - position.current_price) / position.entry_price) * 100
                    
                    position_data = {
                        "symbol": symbol,
                        "side": position.side,
                        "size": position.size,
                        "entry_price": position.entry_price,
                        "current_price": position.current_price,
                        "unrealized_pnl": position.unrealized_pnl,
                        "pnl": position.unrealized_pnl,
                        "pnl_pct": pnl_pct,
                    }

                # 3. AI Analysis (if enabled)
                ai_decision = None
                if self.config.get("ai", {}).get("enabled", False):
                    ai_decision = self.ai_manager.analyze_market(
                        {symbol: market_context},
                        {"positions": [position_data]} if position_data else None
                    )
                    self.logger.info(f"AI Decision: {ai_decision}")

                # 4. Prepare market data for strategies
                strategy_data = {
                    "symbol": symbol,
                    "current_price": market_context["current_price"],
                    "klines": self.data_feed.get_klines(symbol),
                    "rsi14": market_context["rsi14"],
                    "ma5": market_context["ma5"],
                    "ma20": market_context["ma20"],
                    "ls_ratio": market_context["ls_ratio"],
                    "ls_whale_sentiment": market_context["ls_whale_sentiment"],
                    "news_sentiment": market_context["news_sentiment"],
                    "news_score": market_context["news_score"],
                    "position": position_data or {},
                }

                # 5. Run strategies
                strategy_signal = self._run_strategies(symbol, strategy_data)
                
                # 6. Determine final signal (AI takes priority if enabled)
                final_signal = None
                
                if ai_decision and ai_decision.get("decision") == "SELECT_STRATEGY":
                    # Use AI-selected strategy
                    ai_strat_name = ai_decision.get("strategy_name")
                    if ai_strat_name:
                        strategy = self.strategy_registry.create(ai_strat_name)
                        if strategy:
                            final_signal = strategy.generate_signal(strategy_data)
                            # Apply AI's signal preference
                            if ai_decision.get("signal"):
                                ai_signal_action = ai_decision["signal"]
                                # Map AI signal to SignalAction
                                action_map = {
                                    "OPEN_LONG": SignalAction.OPEN_LONG,
                                    "OPEN_SHORT": SignalAction.OPEN_SHORT,
                                    "ADD_LONG": SignalAction.ADD_LONG,
                                    "ADD_SHORT": SignalAction.ADD_SHORT,
                                    "REDUCE_LONG": SignalAction.REDUCE_LONG,
                                    "REDUCE_SHORT": SignalAction.REDUCE_SHORT,
                                    "CLOSE_ALL": SignalAction.CLOSE_ALL,
                                    "HOLD": SignalAction.HOLD,
                                }
                                if ai_signal_action in action_map:
                                    final_signal.action = action_map[ai_signal_action]
                            final_signal.reason = f"AI Selected: {ai_decision.get('reason', '')}"
                            final_signal.confidence = ai_decision.get("confidence", 0.7)
                elif strategy_signal:
                    # Use best strategy signal
                    final_signal = strategy_signal
                else:
                    # Default to HOLD
                    final_signal = Signal.hold("System", "No actionable signal")

                # 7. Execute signal
                if final_signal:
                    result = self.position_manager.execute_signal(
                        final_signal, symbol, account_balance
                    )
                    self.logger.info(f"Execution Result: {result['message']}")

            except Exception as e:
                self.logger.error(f"Error processing {symbol}: {e}", exc_info=True)

        # Log cycle summary
        self.logger.info("\n--- Cycle Summary ---")
        final_summary = self.position_manager.get_position_summary()
        self.logger.info(f"Total Positions: {final_summary['total_positions']}")
        self.logger.info(f"Total Unrealized PnL: ${final_summary['total_unrealized_pnl']:.2f}")

    def start(self):
        """Start the automated trading loop."""
        interval = self.config.get("trading", {}).get("interval", 60)
        
        self.running = True
        self.logger.info(f"Starting trading system with {interval}s interval")
        self.logger.info(f"Symbols: {self.config.get('trading', {}).get('symbols', [])}")
        self.logger.info(f"AI Enabled: {self.config.get('ai', {}).get('enabled', False)}")
        self.logger.info(f"Enabled Strategies: {self._get_enabled_strategies()}")

        # Register signal handlers
        signal.signal(signal.SIGINT, self._signal_handler)
        signal.signal(signal.SIGTERM, self._signal_handler)

        # Initial execution
        self._execute_trading_cycle()
        self.last_execution = time.time()

        # Main loop
        while self.running:
            current_time = time.time()
            elapsed = current_time - self.last_execution

            if elapsed >= interval:
                self._execute_trading_cycle()
                self.last_execution = current_time
            else:
                # Sleep for remaining time
                sleep_time = interval - elapsed
                time.sleep(sleep_time)

    def stop(self):
        """Stop the trading system."""
        self.logger.info("Stopping trading system...")
        self.running = False

    def _signal_handler(self, signum, frame):
        """Handle shutdown signals."""
        self.logger.info(f"Received signal {signum}, shutting down...")
        self.stop()

    def run_once(self):
        """Run a single trading cycle (for testing)."""
        self._execute_trading_cycle()


def main():
    """Main entry point."""
    import argparse
    
    parser = argparse.ArgumentParser(description="Bybit Quantitative Trading System")
    parser.add_argument(
        "--config", "-c",
        default="config.yaml",
        help="Path to configuration file"
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Run only one trading cycle (for testing)"
    )
    
    args = parser.parse_args()

    try:
        system = TradingSystem(args.config)
        
        if args.once:
            system.run_once()
        else:
            system.start()
            
    except KeyboardInterrupt:
        print("\nShutdown requested")
    except Exception as e:
        print(f"Fatal error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
