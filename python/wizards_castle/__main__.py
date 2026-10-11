import argparse
import random

from .game import Game


def main() -> None:
    parser = argparse.ArgumentParser(description="The Wizard's Castle")
    parser.add_argument("--seed", type=int, help="fixed random seed (same castle every time)")
    parser.add_argument("--reveal-map", action="store_true",
                        help="map shows every room, like the IPCO listing did")
    args = parser.parse_args()
    try:
        Game(rng=random.Random(args.seed), reveal_map=args.reveal_map).run()
    except (KeyboardInterrupt, EOFError):
        print()


if __name__ == "__main__":
    main()
