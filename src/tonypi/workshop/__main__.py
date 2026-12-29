"""What shop.spawn starts: `python -m tonypi.workshop run|keep|finish|undo|branch|publish [NAME]`."""

import logging
import sys

from tonypi.workshop import builder, shop


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    what, *name = sys.argv[1:]
    match what:
        case "run":
            builder.Build(*name).run()
        case "branch":
            builder.change_over(*name, shop.load(*name)["branch"])
        case "publish":
            builder.publish_due()
        case "keep" | "finish" | "undo":
            getattr(builder, what)(*name)


if __name__ == "__main__":
    main()
