# Guess the Number, safe-cracker edition. Start it with:  python main.py
# The same file runs in a web browser: pygbag looks for main.py.
import asyncio
import os
import sys

# the shared engine/ folder sits next to the game folders (the web build copies it in beside this file)
here = os.path.dirname(os.path.abspath(__file__))
for folder in (here, os.path.dirname(here)):
    if os.path.isdir(os.path.join(folder, "engine")):
        sys.path.insert(0, folder)
        break

os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"
import pygame  # noqa: F401  (pygbag reads this line to know the game needs pygame)

from safe.game import main

asyncio.run(main())
