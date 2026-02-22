"""
Strategy Registry Module
Central registration and management system for trading strategies
"""
import logging
from typing import Dict, Type, List, Optional, Any
from .base import BaseStrategy, Signal

logger = logging.getLogger("BybitQuant")


class StrategyRegistry:
    """
    Strategy registration and management center.
    
    Usage:
        # Method 1: Decorator
        @StrategyRegistry.register("MA_CROSS")
        class MACrossStrategy(BaseStrategy):
            ...
        
        # Method 2: Direct registration
        StrategyRegistry.register_strategy("RSI_MEAN", RSIStrategy)
        
        # Get strategy
        strategy = StrategyRegistry.get("MA_CROSS")(params={...})
    """

    _strategies: Dict[str, Type[BaseStrategy]] = {}

    @classmethod
    def register(cls, name: str):
        """
        Decorator to register a strategy class.
        
        Args:
            name: Unique strategy identifier
            
        Example:
            @StrategyRegistry.register("MY_STRATEGY")
            class MyStrategy(BaseStrategy):
                ...
        """
        def decorator(strategy_class: Type[BaseStrategy]) -> Type[BaseStrategy]:
            if not issubclass(strategy_class, BaseStrategy):
                raise ValueError(f"Strategy '{name}' must inherit from BaseStrategy")
            
            # Set the name attribute on the class
            strategy_class.name = name
            
            cls._strategies[name] = strategy_class
            logger.info(f"Strategy registered: {name}")
            return strategy_class
        
        return decorator

    @classmethod
    def register_strategy(cls, name: str, strategy_class: Type[BaseStrategy]):
        """Directly register a strategy class."""
        if not issubclass(strategy_class, BaseStrategy):
            raise ValueError(f"Strategy '{name}' must inherit from BaseStrategy")
        
        strategy_class.name = name
        cls._strategies[name] = strategy_class
        logger.info(f"Strategy registered: {name}")

    @classmethod
    def get(cls, name: str) -> Optional[Type[BaseStrategy]]:
        """
        Get a strategy class by name.
        
        Args:
            name: Strategy identifier
            
        Returns:
            Strategy class or None if not found
        """
        return cls._strategies.get(name)

    @classmethod
    def list_all(cls) -> List[str]:
        """List all registered strategy names."""
        return list(cls._strategies.keys())

    @classmethod
    def list_strategies(cls) -> List[Dict[str, Any]]:
        """List all registered strategies with info."""
        return [
            {
                "name": name,
                "description": clazz.description,
                "version": clazz.version,
            }
            for name, clazz in cls._strategies.items()
        ]

    @classmethod
    def create(cls, name: str, params: Optional[Dict[str, Any]] = None) -> Optional[BaseStrategy]:
        """
        Create a strategy instance by name.
        
        Args:
            name: Strategy identifier
            params: Strategy parameters
            
        Returns:
            Strategy instance or None if not found
        """
        strategy_class = cls.get(name)
        if strategy_class is None:
            logger.warning(f"Strategy '{name}' not found")
            return None
        
        return strategy_class(params=params)

    @classmethod
    def is_registered(cls, name: str) -> bool:
        """Check if a strategy is registered."""
        return name in cls._strategies

    @classmethod
    def clear(cls):
        """Clear all registered strategies (mainly for testing)."""
        cls._strategies.clear()
        logger.info("Strategy registry cleared")
