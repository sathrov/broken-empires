"""Entry point for timod_manager application."""

import argparse
import sys

from .app import App
from .constants import MODE_DEV, MODE_RELEASE
from .services.instance_lock import acquire_instance_lock, show_already_running_message


def main():
    """Parse arguments and launch application."""
    # Single instance guard - must run before any UI is created
    if not acquire_instance_lock():
        show_already_running_message()
        sys.exit(0)

    parser = argparse.ArgumentParser(
        prog="timod_manager",
        description="UI for TW3 Pipeline management",
    )
    parser.add_argument(
        "--dev",
        action="store_true",
        help="Launch in DEV mode (shows technical features)",
    )
    parser.add_argument(
        "--post-update",
        action="store_true",
        help="Internal flag: cleanup after auto-update",
    )

    args = parser.parse_args()
    mode = MODE_DEV if args.dev else MODE_RELEASE

    app = App(mode=mode, post_update=args.post_update)
    app.run()


if __name__ == "__main__":
    main()
