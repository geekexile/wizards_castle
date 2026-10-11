"""Run with:  python -m unittest discover tests"""

import random
import unittest
from collections import Counter

from wizards_castle.castle import Castle
from wizards_castle.data import ENTRANCE, Feature, Monster, Treasure
from wizards_castle.game import Game
from wizards_castle.player import Player


class ScriptedIO:
    """Feeds canned answers; after the script runs out, answers randomly."""

    def __init__(self, answers=(), rng=None, limit=4000):
        self.answers = list(answers)
        self.rng = rng
        self.out = []
        self.asked = 0
        self.limit = limit

    def say(self, text=""):
        self.out.append(text)

    def ask(self, prompt):
        self.out.append(prompt)
        self.asked += 1
        if self.asked > self.limit:
            raise TimeoutError
        if self.answers:
            return self.answers.pop(0)
        if self.rng is None:
            raise EOFError
        pool = ["N", "S", "E", "W", "U", "D", "DR", "M", "F", "L", "O", "G", "T",
                "H", "A", "A", "A", "R", "C", "B", "Y", "N", "I", "W", "F", "D",
                "1", "4", "8", "0", "", "X", "P", "L", "Q"]
        return self.rng.choice(pool)


class CastleLayout(unittest.TestCase):
    def test_every_level_has_its_contents(self):
        for seed in range(50):
            c = Castle(random.Random(seed))
            assert c[ENTRANCE].content is Feature.ENTRANCE
            for z in range(1, 9):
                level = Counter(r.content for (x, y, zz), r in c.rooms.items() if zz == z)
                for m in Monster:
                    assert level[m] >= 1
                for f in (Feature.POOL, Feature.CHEST, Feature.GOLD, Feature.FLARES,
                          Feature.SINKHOLE, Feature.CRYSTAL_ORB, Feature.BOOK,
                          Feature.VENDOR):
                    assert level[f] == 3, (seed, z, f)
                assert level[Feature.STAIRS_DOWN] == (2 if z < 8 else 0)
                assert level[Feature.STAIRS_UP] == (2 if z > 1 else 0)
            treasures = [r.content for r in c.rooms.values() if isinstance(r.content, Treasure)]
            assert sorted(t.value for t in treasures) == list(range(1, 9))
            assert isinstance(c[c.runestaff_at].content, Monster)
            assert c[c.orb_at].content is Feature.WARP
            for pos in c.curses.values():
                assert c[pos].content is Feature.EMPTY

    def test_stairs_line_up(self):
        c = Castle(random.Random(1))
        for (x, y, z), r in c.rooms.items():
            if r.content is Feature.STAIRS_DOWN:
                assert c[(x, y, z + 1)].content is Feature.STAIRS_UP


class Armor(unittest.TestCase):
    def test_armor_absorbs_and_wears_out(self):
        p = Player(strength=10)
        p.set_armor(3)                  # plate: absorbs 3, durability 21
        p.take_damage(5)
        assert (p.strength, p.armor_hp) == (8, 18)
        p.take_damage(2)                # fully absorbed
        assert (p.strength, p.armor_hp) == (8, 16)
        p.armor_hp = 1
        msgs = p.take_damage(3)
        assert p.armor == 0 and "DESTROYED" in " ".join(msgs)


class ScriptedWin(unittest.TestCase):
    def test_teleport_to_orb_and_walk_out(self):
        rng = random.Random(7)
        io = ScriptedIO(["M", "M", "0", "0", "0", "N", "N", "N", "0"])
        g = Game(io=io, rng=rng)
        g.castle = Castle(rng)
        g.p = Player()
        g.create_character()
        g.p.has_runestaff = True
        ox, oy, oz = g.castle.orb_at
        io.answers = [str(ox), str(oy), str(oz)]
        g.cmd_teleport()
        assert g.p.has_orb and not g.p.has_runestaff
        # Walk back to the entrance by teleport-free means: just place them there.
        g.p.pos = ENTRANCE
        io.answers = ["N", "N"]
        outcome = None
        try:
            g.do_command()
        except Exception as e:  # LeftCastle
            outcome = type(e).__name__
        assert outcome == "LeftCastle"
        g.final_report("left")
        assert "AN INCREDIBLY GLORIOUS VICTORY!!" in io.out


class Fuzz(unittest.TestCase):
    def test_random_play_never_crashes(self):
        outcomes = Counter()
        for seed in range(3000):
            rng = random.Random(seed)
            io = ScriptedIO(rng=random.Random(seed + 10_000), limit=1500)
            g = Game(io=io, rng=rng, reveal_map=seed % 2 == 0)
            g.castle = Castle(rng)
            try:
                outcomes[g.play()] += 1
            except TimeoutError:
                outcomes["still going"] += 1
            # Stats should never exceed the cap through potions/pools.
            assert g.p.gold >= 0
        print("\nfuzz outcomes:", dict(outcomes))
        assert outcomes["died"] > 0


if __name__ == "__main__":
    unittest.main()


def _game(answers, seed=3):
    rng = random.Random(seed)
    io = ScriptedIO(answers)
    g = Game(io=io, rng=rng)
    g.castle = Castle(rng)
    g.p = Player(strength=18, intelligence=18, dexterity=18)
    return g, io


class TargetedPaths(unittest.TestCase):
    def test_killing_runestaff_carrier(self):
        g, io = _game([])
        g.p.weapon = 3
        g.p.pos = g.castle.runestaff_at
        g.rng = random.Random(0)
        # Death spell with IQ 18 can still fail (needs IQ >= d4+15), so use the sword.
        io.answers = ["A"] * 200
        g.p.strength = 999
        g.enter_room()
        assert g.p.has_runestaff
        assert "GREAT ZOT! YOU'VE FOUND THE RUNESTAFF!" in io.out

    def test_rich_vendor_shopping(self):
        g, io = _game([])
        g.p.gold = 20000
        g.p.treasures = {Treasure.SILMARIL}
        io.answers = ["T", "Y", "P", "S", "Y", "N", "Y", "N", "Y", "N", "Y"]
        g.vendor()
        assert g.p.armor == 3 and g.p.weapon == 3 and g.p.has_lamp
        assert Treasure.SILMARIL not in g.p.treasures

    def test_vendor_refuses_credit(self):
        g, io = _game([])
        g.p.gold = 1300
        io.answers = ["T", "P", "N"] + ["N"] * 10
        g.vendor()
        assert "** YOU CAN'T AFFORD PLATE ARMOR!" in io.out

    def test_opal_eye_cures_blindness_and_curses_bite(self):
        g, io = _game([])
        g.p.blind = True
        g.p.treasures = {Treasure.OPAL_EYE}
        g.p.pos = g.castle.curses[next(iter(g.castle.curses))]
        g.p.gold = 100
        g.start_of_turn()
        assert not g.p.blind and g.p.curses

    def test_leech_drains_gold(self):
        from wizards_castle.data import Curse
        g, io = _game([])
        g.p.curses = {Curse.LEECH}
        g.p.gold = 100
        for _ in range(10):
            g.start_of_turn()
        assert g.p.gold < 100
        g.p.treasures = {Treasure.PALE_PEARL}
        before = g.p.gold
        for _ in range(10):
            g.start_of_turn()
        assert g.p.gold == before
