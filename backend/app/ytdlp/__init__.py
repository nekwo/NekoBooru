"""yt-dlp in a process of its own, which uploads/ytdlp.py starts and talks to.

Everything in here runs in that process. It imports nothing that loads the settings or the
database: every download would wait for that, and a page yt-dlp reads would stand beside them.
"""

# What the packaged app is started with to be that process; elsewhere it is `python -m app.ytdlp`.
CHILD_ARGUMENT = "--ytdlp"
