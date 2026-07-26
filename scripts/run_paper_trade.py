"""
Paper trading entry point (convenience alias).
Usage: python scripts/run_paper_trade.py
"""

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Paper mode is just run_bot.py with --paper flag
import asyncio
from scripts.run_bot import main

if __name__ == "__main__":
    asyncio.run(main(paper_mode=True))
