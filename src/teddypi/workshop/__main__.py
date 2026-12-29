"""What shop.spawn starts: `python -m teddypi.workshop run|keep|finish|undo|branch|take_in|publish [NAME]`. And what tools/update.sh asks
for when something that he had built himself does not fit the new version: `python -m teddypi.workshop bring_back BRANCH`."""

import logging
import sys

from teddypi.workshop import builder, shop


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
        case "bring_back":
            print(shop.bring_back(*name)["says"])
        case "keep" | "finish" | "undo" | "take_in":
            getattr(builder, what)(*name)


if __name__ == "__main__":
    main()
