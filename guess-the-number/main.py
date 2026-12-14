# Guess the Number, safe-cracker edition. Start it with:  python main.py
# The same file runs in a web browser: pygbag looks for main.py.
import asyncio
import os

os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"
import pygame  # noqa: F401  (pygbag reads this line to know the game needs pygame)

from safe.game import main

asyncio.run(main())
