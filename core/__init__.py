"""Core package untuk CekLabel Auto."""

from .models import Product
from .parser import parse_ingredients
from .scraper import scrape_open_food_facts, load_products, get_database_stats

__all__ = ["Product", "parse_ingredients", "scrape_open_food_facts", "load_products", "get_database_stats"]
