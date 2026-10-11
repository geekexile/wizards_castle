"""
The castle map: 8 levels of 8x8 rooms, plus where the special items hide.

BASIC used one flat array L(1..512) indexed by FND(Z) = 64*(Z-1)+8*(X-1)+Y,
and stored "unexplored" by adding 100 to a room's code. Here a room is a
small object with its contents and an `explored` flag, stored in a dict
keyed by (x, y, z).

Coordinates follow the original: x = row (1 is north), y = column
(1 is west), z = level (1 is the top). Moving off one edge wraps around to
the other (BASIC FNB()).
"""

import random
from dataclasses import dataclass

from .data import (ENTRANCE, LEVELS, SIZE, Content, Curse, Feature, Monster,
                   Treasure)

Pos = tuple[int, int, int]


def wrap(n: int) -> int:
    """FNB(): 0 -> 8 and 9 -> 1, so the castle wraps around at the edges."""
    return (n - 1) % SIZE + 1


@dataclass
class Room:
    content: Content
    explored: bool = False


class Castle:
    def __init__(self, rng: random.Random):
        self.rng = rng
        self.rooms: dict[Pos, Room] = {}
        self.curses: dict[Curse, Pos] = {}
        self.runestaff_at: Pos | None = None
        self.orb_at: Pos | None = None
        self._generate()

    # ---- access -------------------------------------------------------------

    def __getitem__(self, pos: Pos) -> Room:
        return self.rooms[pos]

    def random_pos(self) -> Pos:
        r = self.rng.randint
        return (r(1, SIZE), r(1, SIZE), r(1, LEVELS))

    # ---- generation (BASIC lines 1520-2010) -----------------------------------

    def _place(self, content: Content, z: int) -> Pos:
        """Put `content` in a random still-empty room on level z (BASIC 9590)."""
        while True:
            pos = (self.rng.randint(1, SIZE), self.rng.randint(1, SIZE), z)
            if self.rooms[pos].content is Feature.EMPTY and pos not in self._reserved:
                self.rooms[pos].content = content
                return pos

    def _generate(self) -> None:
        self._reserved: set[Pos] = set()   # empty rooms that must stay empty (curses)
        for z in range(1, LEVELS + 1):
            for x in range(1, SIZE + 1):
                for y in range(1, SIZE + 1):
                    self.rooms[(x, y, z)] = Room(Feature.EMPTY)

        self.rooms[ENTRANCE].content = Feature.ENTRANCE

        # Two staircases down on each of levels 1-7, each landing on an up
        # staircase directly below.
        for z in range(1, LEVELS):
            for _ in range(2):
                x, y, _z = self._place(Feature.STAIRS_DOWN, z)
                self.rooms[(x, y, z + 1)].content = Feature.STAIRS_UP

        # Every level: one of each monster, three each of the eight
        # "furnishings", and three vendors.
        furnishings = [Feature.POOL, Feature.CHEST, Feature.GOLD, Feature.FLARES,
                       Feature.WARP, Feature.SINKHOLE, Feature.CRYSTAL_ORB, Feature.BOOK]
        for z in range(1, LEVELS + 1):
            for m in Monster:
                self._place(m, z)
            for _ in range(3):
                for f in furnishings:
                    self._place(f, z)
                self._place(Feature.VENDOR, z)

        # One of each treasure, each on a random level.
        for t in Treasure:
            self._place(t, self.rng.randint(1, LEVELS))

        # Curses sit in ordinary empty rooms. BASIC "placed" code 101 (empty)
        # to pick the spot; we reserve it so nothing else lands there.
        for curse in Curse:
            pos = self._pick_empty(self.rng.randint(1, LEVELS))
            self._reserved.add(pos)
            self.curses[curse] = pos

        # The Runestaff is carried by one extra, randomly chosen monster.
        monster = self.rng.choice(list(Monster))
        self.runestaff_at = self._place(monster, self.rng.randint(1, LEVELS))

        # The Orb of Zot looks exactly like an ordinary warp.
        self.orb_at = self._place(Feature.WARP, self.rng.randint(1, LEVELS))

        self.rooms[ENTRANCE].explored = True  # BASIC also reveals it on entry

    def _pick_empty(self, z: int) -> Pos:
        while True:
            pos = (self.rng.randint(1, SIZE), self.rng.randint(1, SIZE), z)
            if self.rooms[pos].content is Feature.EMPTY and pos not in self._reserved:
                return pos
