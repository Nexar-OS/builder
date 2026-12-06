from pathlib import Path
from builder.source import GitSource

GitSource(
    name="depot_tools",
    url="https://chromium.googlesource.com/chromium/tools/depot_tools.git",
    depth=1,
).download(Path("out"))