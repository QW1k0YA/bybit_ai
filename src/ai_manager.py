"""
AI Manager Module
Handles AI-based decision making for strategy selection and market analysis
"""
import json
import logging
import os
import requests
from typing import Dict, Any, Optional, List
from pathlib import Path

logger = logging.getLogger("BybitQuant")


class AIManager:
    """
    AI decision management core.
    
    Features:
    - Load system prompt from file
    - Analyze market data with LLM
    - Select or configure strategies
    - Parse AI responses into actionable signals
    """

    def __init__(self, config: Dict[str, Any], strategy_registry=None):
        """
        Initialize AI Manager.
        
        Args:
            config: AI configuration from config.yaml
            strategy_registry: StrategyRegistry instance for available strategies
        """
        self.config = config.get("ai", {})
        self.registry = strategy_registry
        self.system_prompt = self._load_system_prompt()
        self._api_available = bool(self.config.get("api_key") and self.config.get("api_key") != "YOUR_AI_KEY")

    def _load_system_prompt(self) -> str:
        """Load AI system prompt from file."""
        prompt_path = self.config.get("prompt_file", "prompts/ai_system_prompt.txt")
        
        # Try relative to current directory first
        path = Path(prompt_path)
        if not path.exists():
            # Try relative to this file's directory
            path = Path(__file__).parent.parent / prompt_path
        
        if not path.exists():
            # Try relative to project root
            path = Path(__file__).parent.parent.parent / prompt_path
            
        if path.exists():
            content = path.read_text(encoding="utf-8")
            
            # Inject available strategies into prompt
            if self.registry:
                available_strats = self.registry.list_all()
                content += f"\n\n# Available Strategies\n"
                for strat in available_strats:
                    content += f"- {strat}\n"
            
            logger.info(f"Loaded AI system prompt from {path}")
            return content
        else:
            logger.warning(f"Prompt file not found: {prompt_path}. Using default.")
            return self._get_default_prompt()

    def _get_default_prompt(self) -> str:
        """Return default system prompt."""
        return """
# Role
You are a professional cryptocurrency quantitative trading analyst.

# Task
Analyze market data (K-lines, long/short ratio, news sentiment) and select the best strategy 
from the available list, or recommend HOLD if market conditions are unclear.

# Constraints
1. Output ONLY valid JSON format, no markdown code blocks.
2. If market is unclear, choose "HOLD".
3. Confidence must be between 0.0 and 1.0.

# Output Format
{
    "decision": "SELECT_STRATEGY" | "HOLD",
    "strategy_name": "Strategy name from available list",
    "signal": "OPEN_LONG" | "OPEN_SHORT" | "ADD_LONG" | "ADD_SHORT" | "REDUCE_LONG" | "REDUCE_SHORT" | "CLOSE_ALL" | "HOLD",
    "confidence": 0.0-1.0,
    "stop_loss": price or null,
    "take_profit": price or null,
    "reason": "Brief explanation"
}
"""

    def analyze_market(
        self,
        market_context: Dict[str, Any],
        positions: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Analyze market data and generate trading decision.
        
        Args:
            market_context: Market data from DataFeed
            positions: Current positions info
            
        Returns:
            AI decision dictionary
        """
        if not self.config.get("enabled", False):
            logger.debug("AI is disabled, returning HOLD")
            return {"decision": "HOLD", "reason": "AI disabled"}

        if not self._api_available:
            logger.warning("AI API key not configured, using mock decision")
            return self._mock_decision(market_context)

        logger.info("AI is analyzing market data...")

        # Build user message
        user_content = self._build_user_message(market_context, positions)

        try:
            # Call LLM API
            ai_response = self._call_llm_api(user_content)
            
            # Parse response
            decision = self._parse_response(ai_response)
            
            logger.info(f"AI Decision: {decision.get('decision')} | Strategy: {decision.get('strategy_name')} | Signal: {decision.get('signal')}")
            
            return decision

        except Exception as e:
            logger.error(f"AI analysis failed: {e}")
            return {"decision": "HOLD", "reason": f"AI error: {str(e)}"}

    def _build_user_message(
        self,
        market_context: Dict[str, Any],
        positions: Optional[Dict[str, Any]],
    ) -> str:
        """Build user message for LLM."""
        message = "## Current Market Data\n\n"
        
        for symbol, data in market_context.items():
            if data is None:
                continue
                
            message += f"### {symbol}\n"
            message += f"- Current Price: ${data.get('current_price', 'N/A')}\n"
            message += f"- 1h Change: {data.get('price_change_1h', 0):.2f}%\n"
            message += f"- 24h Change: {data.get('price_change_24h', 0):.2f}%\n"
            
            # Technical indicators
            message += "\n#### Technical Indicators\n"
            if data.get('ma5') and data.get('ma20'):
                message += f"- MA5: ${data['ma5']:.2f}\n"
                message += f"- MA20: ${data['ma20']:.2f}\n"
            if data.get('rsi14'):
                rsi = data['rsi14']
                rsi_status = "Overbought" if rsi > 70 else ("Oversold" if rsi < 30 else "Neutral")
                message += f"- RSI(14): {rsi:.1f} ({rsi_status})\n"
            if data.get('macd') and data.get('macd_signal'):
                macd_status = "Bullish" if data['macd'] > data['macd_signal'] else "Bearish"
                message += f"- MACD: {data['macd']:.4f} (Signal: {data['macd_signal']:.4f}) [{macd_status}]\n"
            
            # Sentiment data
            message += "\n#### Sentiment Data\n"
            message += f"- Long/Short Ratio: {data.get('ls_ratio', 1):.2f}\n"
            message += f"- Whale Sentiment: {data.get('ls_whale_sentiment', 'N/A')}\n"
            message += f"- News Sentiment: {data.get('news_sentiment', 'N/A')} (Score: {data.get('news_score', 0)})\n"
            
            # Recent price action
            if data.get('last_5_closes'):
                closes = data['last_5_closes']
                trend = "[UP]" if closes[-1] > closes[0] else "[DOWN]"
                message += f"\n#### Recent Price Action (5 candles) {trend}\n"
                message += f"  Prices: {[f'{c:.1f}' for c in closes]}\n"
        
        # Position info
        if positions and positions.get('positions'):
            message += "\n## Current Positions\n"
            for pos in positions['positions']:
                pnl_val = pos.get('pnl', 0) or 0
                pnl_pct_val = pos.get('pnl_pct', 0) or 0
                pnl_icon = "[+]" if pnl_val > 0 else ("[-]" if pnl_val < 0 else "[=]")
                message += f"- {pos['symbol']}: {pos['side']} {pos['size']} | "
                message += f"PnL: {pnl_icon} ${pnl_val:.2f} ({pnl_pct_val:.2f}%)\n"
        
        message += "\n## Task\nBased on the above data, provide your trading decision in JSON format."
        
        return message

    def _call_llm_api(self, user_content: str) -> str:
        """
        Call LLM API and get response.
        
        Args:
            user_content: User message content
            
        Returns:
            Raw API response text
        """
        headers = {
            "Authorization": f"Bearer {self.config.get('api_key')}",
            "Content-Type": "application/json"
        }
        
        payload = {
            "model": self.config.get("model", "gpt-4"),
            "messages": [
                {"role": "system", "content": self.system_prompt},
                {"role": "user", "content": user_content}
            ],
            "temperature": self.config.get("temperature", 0.2),
            "max_tokens": 500,
        }
        
        endpoint = self.config.get("endpoint", "https://api.openai.com/v1/chat/completions")
        
        response = requests.post(endpoint, json=payload, headers=headers, timeout=30)
        response.raise_for_status()
        
        ai_text = response.json()["choices"][0]["message"]["content"]
        logger.debug(f"AI Raw Response: {ai_text}")
        
        return ai_text

    def _mock_decision(self, market_context: Dict[str, Any]) -> Dict[str, Any]:
        """
        Generate mock decision for testing without API.
        
        This uses simple heuristics to simulate AI behavior.
        """
        import random
        
        if not market_context:
            return {"decision": "HOLD", "reason": "No data"}

        # Pick first symbol
        symbol = list(market_context.keys())[0]
        data = market_context[symbol]
        
        if data is None:
            return {"decision": "HOLD", "reason": "No data"}

        # Simple heuristic-based decision
        rsi = data.get('rsi14', 50)
        ls_ratio = data.get('ls_ratio', 1)
        news_score = data.get('news_score', 0)
        
        decision = {"decision": "HOLD", "reason": "Mock decision"}
        
        # RSI-based signals
        if rsi < 30 and ls_ratio < 1:
            decision = {
                "decision": "SELECT_STRATEGY",
                "strategy_name": "RSI_MEAN",
                "signal": "OPEN_LONG",
                "confidence": 0.7,
                "stop_loss": data.get('current_price', 0) * 0.97,
                "take_profit": data.get('current_price', 0) * 1.04,
                "reason": f"RSI oversold ({rsi:.1f}) + bearish sentiment = contrarian long"
            }
        elif rsi > 70 and ls_ratio > 1.3:
            decision = {
                "decision": "SELECT_STRATEGY",
                "strategy_name": "RSI_MEAN",
                "signal": "OPEN_SHORT",
                "confidence": 0.7,
                "stop_loss": data.get('current_price', 0) * 1.03,
                "take_profit": data.get('current_price', 0) * 0.96,
                "reason": f"RSI overbought ({rsi:.1f}) + bullish sentiment = contrarian short"
            }
        # MA-based signals
        elif data.get('ma5') and data.get('ma20'):
            if data['ma5'] > data['ma20'] * 1.001:
                decision = {
                    "decision": "SELECT_STRATEGY",
                    "strategy_name": "MA_CROSS",
                    "signal": "OPEN_LONG",
                    "confidence": 0.65,
                    "stop_loss": data.get('ma20', 0),
                    "take_profit": data.get('current_price', 0) * 1.03,
                    "reason": f"MA5 ({data['ma5']:.1f}) > MA20 ({data['ma20']:.1f})"
                }
            elif data['ma5'] < data['ma20'] * 0.999:
                decision = {
                    "decision": "SELECT_STRATEGY",
                    "strategy_name": "MA_CROSS",
                    "signal": "OPEN_SHORT",
                    "confidence": 0.65,
                    "stop_loss": data.get('ma20', 0),
                    "take_profit": data.get('current_price', 0) * 0.97,
                    "reason": f"MA5 ({data['ma5']:.1f}) < MA20 ({data['ma20']:.1f})"
                }

        return decision

    def _parse_response(self, ai_text: str) -> Dict[str, Any]:
        """
        Parse AI response text into structured decision.
        
        Args:
            ai_text: Raw response text from LLM
            
        Returns:
            Structured decision dictionary
        """
        try:
            # Clean markdown code blocks
            ai_text = ai_text.replace("```json", "").replace("```", "").strip()
            
            # Try to find JSON in response
            start = ai_text.find("{")
            end = ai_text.rfind("}") + 1
            
            if start != -1 and end > start:
                json_str = ai_text[start:end]
                decision = json.loads(json_str)
                
                # Validate required fields
                required = ["decision"]
                for field in required:
                    if field not in decision:
                        raise ValueError(f"Missing required field: {field}")
                
                # Set defaults for optional fields
                decision.setdefault("strategy_name", None)
                decision.setdefault("signal", "HOLD")
                decision.setdefault("confidence", 0.5)
                decision.setdefault("stop_loss", None)
                decision.setdefault("take_profit", None)
                decision.setdefault("reason", "")
                
                # Validate strategy if SELECT_STRATEGY
                if decision["decision"] == "SELECT_STRATEGY":
                    strat_name = decision.get("strategy_name")
                    if self.registry and strat_name not in self.registry.list_all():
                        logger.warning(f"AI selected invalid strategy: {strat_name}")
                        decision["decision"] = "HOLD"
                        decision["reason"] = f"Invalid strategy: {strat_name}"
                
                return decision
            else:
                raise ValueError("No JSON found in response")
                
        except json.JSONDecodeError as e:
            logger.error(f"JSON parse error: {e}")
            return {"decision": "HOLD", "reason": "Failed to parse AI response"}
        except Exception as e:
            logger.error(f"Parse error: {e}")
            return {"decision": "HOLD", "reason": f"Parse error: {str(e)}"}

    def get_strategy_recommendation(
        self,
        market_context: Dict[str, Any],
        strategy_performances: Optional[Dict[str, float]] = None,
    ) -> Optional[str]:
        """
        Get AI recommendation for which strategy to use.
        
        Args:
            market_context: Current market data
            strategy_performances: Historical performance of each strategy
            
        Returns:
            Recommended strategy name or None
        """
        decision = self.analyze_market(market_context)
        
        if decision.get("decision") == "SELECT_STRATEGY":
            return decision.get("strategy_name")
        
        return None

    def generate_commentary(self, market_context: Dict[str, Any]) -> str:
        """
        Generate human-readable market commentary.
        
        Args:
            market_context: Current market data
            
        Returns:
            Commentary text
        """
        commentary = "📊 Market Analysis\n\n"
        
        for symbol, data in market_context.items():
            if data is None:
                continue
                
            commentary += f"**{symbol}**\n"
            commentary += f"Price: ${data.get('current_price', 0):,.2f}\n"

            # Trend analysis
            if data.get('ma5') and data.get('ma20'):
                if data['ma5'] > data['ma20']:
                    commentary += "Trend: [BULLISH] (MA5 > MA20)\n"
                else:
                    commentary += "Trend: [BEARISH] (MA5 < MA20)\n"

            # RSI status
            rsi = data.get('rsi14', 50)
            if rsi > 70:
                commentary += f"RSI: [OVERBOUGHT] ({rsi:.1f})\n"
            elif rsi < 30:
                commentary += f"RSI: [OVERSOLD] ({rsi:.1f})\n"
            else:
                commentary += f"RSI: [NEUTRAL] ({rsi:.1f})\n"
            
            # Sentiment
            ls_ratio = data.get('ls_ratio', 1)
            if ls_ratio > 1.3:
                commentary += f"Sentiment: 🐂 Too many longs ({ls_ratio:.2f})\n"
            elif ls_ratio < 0.8:
                commentary += f"Sentiment: 🐻 Too many shorts ({ls_ratio:.2f})\n"
            else:
                commentary += f"Sentiment: ➖ Balanced ({ls_ratio:.2f})\n"
            
            commentary += "\n"
        
        return commentary
