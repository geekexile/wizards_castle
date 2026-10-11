"""
Everything about the adventurer.

BASIC kept the player in ~30 two-letter globals. The mapping:
    ST IQ DX  -> strength, intelligence, dexterity
    RC SX     -> race, sex (1 = male)
    GP FL     -> gold, flares
    WV AV AH  -> weapon, armor, armor_hp (armor durability)
    LF        -> has_lamp
    T(1..8)   -> treasures (set)        TC -> len(treasures)
    RF OF     -> has_runestaff, has_orb
    BL BF     -> blind, book_stuck
    C(n,4)    -> curses (set)
    T         -> turns                  H  -> last_meal
    VF        -> vendors_angry
    X Y Z     -> pos
"""

from dataclasses import dataclass, field

from .castle import Pos
from .data import (ARMOR_DURABILITY_PER_POINT, ARMORS, ENTRANCE, STAT_MAX,
                   WEAPONS, Curse, Race, Treasure)


class PlayerDied(Exception):
    """Raised the moment strength, intelligence or dexterity drops below 1."""


@dataclass
class Player:
    race: Race = Race.HUMAN
    male: bool = False
    strength: int = 0
    intelligence: int = 0
    dexterity: int = 0
    gold: int = 60
    flares: int = 0
    weapon: int = 0
    armor: int = 0
    armor_hp: int = 0
    has_lamp: bool = False
    treasures: set[Treasure] = field(default_factory=set)
    curses: set[Curse] = field(default_factory=set)
    has_runestaff: bool = False
    has_orb: bool = False
    blind: bool = False
    book_stuck: bool = False
    vendors_angry: bool = False
    turns: int = 1
    last_meal: int = 0
    pos: Pos = ENTRANCE
    last_direction: str = ""   # used when walking through a warp / after gas

    # ---- display helpers ------------------------------------------------------

    @property
    def race_name(self) -> str:
        return self.race.name

    @property
    def weapon_name(self) -> str:
        return WEAPONS[self.weapon]

    @property
    def armor_name(self) -> str:
        return ARMORS[self.armor]

    # ---- state checks -----------------------------------------------------------

    def cursed_with(self, curse: Curse) -> bool:
        """A curse only bites if you lack the treasure that protects against it."""
        return curse in self.curses and curse.value not in self.treasures

    def check_alive(self) -> None:
        if self.strength < 1 or self.intelligence < 1 or self.dexterity < 1:
            raise PlayerDied()

    @staticmethod
    def capped(value: int) -> int:
        """FNC(): raise a stat but never above 18."""
        return min(value, STAT_MAX)

    # ---- equipment ------------------------------------------------------------------

    def set_armor(self, level: int) -> None:
        self.armor = level
        self.armor_hp = level * ARMOR_DURABILITY_PER_POINT

    def take_damage(self, amount: int) -> list[str]:
        """Apply a hit through armor (BASIC 8740-8830). Returns messages.

        Armor soaks up to its rating per hit; whatever it soaks comes off its
        durability. When durability goes negative the armor is destroyed.
        """
        msgs = []
        if self.armor > 0:
            absorbed = min(self.armor, amount)
            amount -= absorbed
            self.armor_hp -= absorbed
            if self.armor_hp < 0:
                self.armor = 0
                self.armor_hp = 0
                msgs.append("")
                msgs.append("YOUR ARMOR HAS BEEN DESTROYED . . . GOOD LUCK!")
        self.strength -= amount
        return msgs
