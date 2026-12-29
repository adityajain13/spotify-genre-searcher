import os
import sys

# Import spotify_genre and config.py from this folder, whatever the working directory is.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from spotify_genre import main

if __name__ == "__main__":
    main()
