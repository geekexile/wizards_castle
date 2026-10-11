"""
Static game data: what can be in a room, the monsters, the treasures,
races, weapons and armor.

In the BASIC version all of this lived in DATA statements (lines 9470-9580)
and was READ into parallel string arrays:
    C$(1..34)  room descriptions     I$(1..34)  one-letter map symbols
    W$(1..8)   weapon/armor names    E$(1..8)   meal names ("STEW", ...)
    R$(1..4)   race names
A room was then just an integer index into C$/I$ (plus 100 if unexplored).
Here each kind of thing is its own Enum, so the code can say
`Monster.DRAGON` instead of "room code 24".
"""

from enum import Enum


def with_article(noun: str) -> str:
    """'ORC' -> 'AN ORC', 'TROLL' -> 'A TROLL'."""
    return ("AN " if noun[0] in "AEIOU" else "A ") + noun


class Feature(Enum):
    """Non-monster, non-treasure room contents. Value = (description, map symbol).

    BASIC codes 1-12 and 25 (vendor).
    """
    EMPTY = ("AN EMPTY ROOM", ".")          # 1
    ENTRANCE = ("THE ENTRANCE", "E")         # 2
    STAIRS_UP = ("STAIRS GOING UP", "U")     # 3
    STAIRS_DOWN = ("STAIRS GOING DOWN", "D") # 4
    POOL = ("A POOL", "P")                   # 5
    CHEST = ("A CHEST", "C")                 # 6
    GOLD = ("GOLD PIECES", "G")              # 7
    FLARES = ("FLARES", "F")                 # 8
    WARP = ("A WARP", "W")                   # 9  (the Orb of Zot hides in one warp)
    SINKHOLE = ("A SINKHOLE", "S")           # 10
    CRYSTAL_ORB = ("A CRYSTAL ORB", "O")     # 11
    BOOK = ("A BOOK", "B")                   # 12
    VENDOR = ("A VENDOR", "V")               # 25

    @property
    def description(self) -> str:
        return self.value[0]

    @property
    def symbol(self) -> str:
        return self.value[1]


class Monster(Enum):
    """The twelve monsters, in order of toughness. BASIC codes 13-24.

    Value = rank 1..12 (the BASIC variable A in the combat code).
    """
    KOBOLD = 1
    ORC = 2
    WOLF = 3
    GOBLIN = 4
    OGRE = 5
    TROLL = 6
    BEAR = 7
    MINOTAUR = 8
    GARGOYLE = 9
    CHIMERA = 10
    BALROG = 11
    DRAGON = 12

    @property
    def description(self) -> str:
        return with_article(self.name)

    @property
    def symbol(self) -> str:
        return "M"


class Treasure(Enum):
    """The eight treasures. BASIC codes 26-33; value = index 1..8 (T(1..8)).

    Some of them protect you from a curse or ailment (see Curse and
    game.py `_cures`). The vendor pays up to value*1500 GP for one.
    """
    RUBY_RED = 1      # protects against lethargy
    NORN_STONE = 2
    PALE_PEARL = 3    # protects against the leech
    OPAL_EYE = 4      # cures blindness
    GREEN_GEM = 5     # protects against forgetfulness
    BLUE_FLAME = 6    # dissolves a book stuck to your hands
    PALANTIR = 7
    SILMARIL = 8

    @property
    def title(self) -> str:
        return "THE " + self.name.replace("_", " ")

    @property
    def description(self) -> str:
        return self.title

    @property
    def symbol(self) -> str:
        return "T"


# Anything that can occupy a room.
Content = Feature | Monster | Treasure


class Curse(Enum):
    """Three curses hidden in random empty rooms. Value = protecting treasure.

    BASIC: C(1..3, 1..4) held X,Y,Z and an active flag for each curse.
    """
    LETHARGY = Treasure.RUBY_RED        # you lose extra turns, monsters strike first
    LEECH = Treasure.PALE_PEARL         # you lose 1-5 GP every turn
    FORGETFULNESS = Treasure.GREEN_GEM  # you forget a random explored room each turn


class Race(Enum):
    """Value = index 1..4 from the BASIC R$() array. Order matters for stats."""
    HOBBIT = 1
    ELF = 2
    HUMAN = 3
    DWARF = 4

    @property
    def letter(self) -> str:
        # The BASIC prompt matched on the first letter of R$(), where R$(3)
        # was temporarily "MAN" so that typing M meant human.
        return "M" if self is Race.HUMAN else self.name[0]

    @property
    def base_strength(self) -> int:
        return 2 + 2 * self.value      # hobbit 4, elf 6, human 8, dwarf 10

    @property
    def base_dexterity(self) -> int:
        return 14 - 2 * self.value     # hobbit 12, elf 10, human 8, dwarf 6

    @property
    def bonus_points(self) -> int:
        # Line 2150: OT=OT+4*(RC=1). In Microsoft BASIC a true comparison is -1,
        # so this SUBTRACTS 4 for hobbits: they get 4 points instead of 8.
        # Kept as the BASIC actually behaves.
        return 4 if self is Race.HOBBIT else 8


BASE_INTELLIGENCE = 8
STAT_MAX = 18          # FNC(): stats from potions/pools are capped at 18

# Index 0..3 = weapon value (damage per hit) / armor value (damage absorbed per hit)
WEAPONS = ["NO WEAPON", "DAGGER", "MACE", "SWORD"]
ARMORS = ["NO ARMOR", "LEATHER", "CHAINMAIL", "PLATE"]
ARMOR_DURABILITY_PER_POINT = 7   # AH = AV * 7

MEALS = ["SANDWICH", "STEW", "SOUP", "BURGER", "ROAST", "FILET", "TACO", "PIE"]

LEVELS = 8          # the castle is 8 x 8 x 8
SIZE = 8
ENTRANCE = (1, 4, 1)  # (x=row, y=column, z=level); row 1 is the north edge
