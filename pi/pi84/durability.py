"""Durable local writes: publish file data before its directory entry."""
import os
from pathlib import Path


def sync_dir(path):
    fd = os.open(Path(path), os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def replace_synced(source, destination):
    """Source must already be flushed and fsynced, on the same filesystem."""
    destination = Path(destination)
    os.replace(source, destination)
    sync_dir(destination.parent)
