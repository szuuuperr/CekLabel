"""Core automation package for CekLabel Auto.

Modules are importable by the Flask web app and runnable via CLI/bot.
"""

from .models import Product, RuleHit, ScanReport
from .parser import parse_ingredients
from .rules import evaluate, rule

__all__ = [
    "Product",
    "RuleHit",
    "ScanReport",
    "parse_ingredients",
    "evaluate",
    "rule",
]