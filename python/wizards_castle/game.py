"""
The game itself: character creation, the turn loop, every command,
combat, the vendor, and the end-of-game report.

How the BASIC control flow maps onto this file
----------------------------------------------
The BASIC program is one big GOTO web. Its skeleton is:

    2070-2880  create character, then GOTO 5920
    5920       "enter room": show status, react to what's in the room
               (gold, warp, monster, vendor...), then GOTO 2920
    2920       "start of turn": tick the clock, apply curses, random
               flavor event, then read a command
    3440       dispatch the command; most commands GOTO 2920 when done,
               movement commands GOTO 5920 (enter the new room)

Here that becomes:

    play()            -> create_character(); enter_room(); loop forever:
                         start_of_turn(); do_command()
    enter_room()      -> 5920-6200, as a loop so warps/sinkholes/fleeing
                         can chain into the next room without GOTO
    combat()          -> 7390-8730
    vendor()          -> 6200-7380

Game endings (death, leaving, quitting) are exceptions that unwind straight
back to play(), which is what the BASIC did with GOTO 8840 / 8960 / 9080.

Behavior is kept faithful to this BASIC listing. Where the listing has a
clear bug, the fix is marked with  # FIX:  and explained in the README.
"""

import random

from .castle import Castle, Pos, wrap
from .data import (ARMORS, BASE_INTELLIGENCE, ENTRANCE, MEALS, SIZE, Curse,
                   Feature, Monster, Race, Treasure, WEAPONS, with_article)
from .player import Player, PlayerDied


class LeftCastle(Exception):
    pass


class QuitGame(Exception):
    pass


YES_NO = "** PLEASE ANSWER YES OR NO"
DIRECTIONS = {"N": (-1, 0), "S": (1, 0), "W": (0, -1), "E": (0, 1)}
VENDOR_RANK = 13   # in combat a vendor counts as monster #13


class ConsoleIO:
    """All input/output goes through here so tests can script a game."""

    def say(self, text: str = "") -> None:
        print(text)

    def ask(self, prompt: str) -> str:
        return input(prompt).strip().upper()


class Game:
    def __init__(self, io=None, rng: random.Random | None = None,
                 reveal_map: bool = False):
        self.io = io or ConsoleIO()
        self.rng = rng or random.Random()
        # This IPCO listing shows the whole level on the map (line 4150's
        # comment: "LET Q=34 TO HIDE ROOMS"). The original game showed "?"
        # for unexplored rooms. Default here is the original behavior.
        self.reveal_map = reveal_map
        self.castle: Castle
        self.p: Player

    # ================================================================ helpers

    def say(self, text: str = "") -> None:
        self.io.say(text)

    def ask(self, prompt: str) -> str:
        return self.io.ask(prompt)

    def d(self, sides: int) -> int:
        """FNA(): roll 1..sides."""
        return self.rng.randint(1, sides)

    def choice(self) -> str:
        """BASIC 9830: blank line, 'YOUR CHOICE?', first letter of reply."""
        self.say()
        return self.ask("YOUR CHOICE? ")[:1]

    def yes_no(self, question: str) -> bool:
        """Keep asking until the reply starts with Y or N."""
        while True:
            reply = self.ask(question + "? ")[:1]
            if reply in ("Y", "N"):
                return reply == "Y"
            self.say()
            self.say(YES_NO)
            self.say()

    def room_here(self):
        return self.castle[self.p.pos]

    def location_line(self, pos: Pos | None = None) -> str:
        x, y, z = pos or self.p.pos
        return f"YOU ARE AT ( {x} , {y} ) LEVEL {z} ."

    def stars(self) -> None:
        self.say("*" * 64)
        self.say()

    # =========================================================== top level

    def run(self) -> None:
        """Play games until the player declines another."""
        first = True
        while True:
            self.castle = Castle(self.rng)
            if first:
                self.intro()
            outcome = self.play()
            if not self.final_report(outcome):
                break
            first = False

    def play(self) -> str:
        self.p = Player()
        self.create_character()
        self.say(f"OK, {self.p.race_name}, YOU ARE NOW ENTERING THE CASTLE!")
        try:
            self.enter_room()
            while True:
                self.start_of_turn()
                self.do_command()
        except PlayerDied:
            return "died"
        except LeftCastle:
            return "left"
        except QuitGame:
            return "quit"

    def intro(self) -> None:
        self.stars()
        self.say(" " * 15 + "* * * THE WIZARD'S CASTLE * * *")
        self.say()
        self.stars()
        for line in (
            "MANY CYCLES AGO, IN THE KINGDOM OF N'DIC, THE GNOMIC",
            "WIZARD ZOT FORGED HIS GREAT *ORB OF POWER*. HE SOON",
            "VANISHED, LEAVING BEHIND HIS VAST SUBTERRANEAN CASTLE",
            "FILLED WITH ESURIENT MONSTERS, FABULOUS TREASURES, AND",
            "THE INCREDIBLE *ORB OF ZOT*. FROM THAT TIME HENCE, MANY",
            "A BOLD YOUTH HAS VENTURED INTO THE WIZARD'S CASTLE. AS",
            "OF NOW, *NONE* HAS EVER EMERGED VICTORIOUSLY! BEWARE!!",
        ):
            self.say(line)
        self.say()

    # ==================================================== character creation

    def create_character(self) -> None:
        p = self.p
        self.say("ALL RIGHT, BOLD ONE.")

        # --- race (2090-2180)
        while True:
            self.say("YOU MAY BE AN ELF, DWARF, MAN, OR HOBBIT.")
            letter = self.choice()
            race = next((r for r in Race if letter and r.letter == letter), None)
            self.say()
            if race:
                break
            self.say("** THAT WAS INCORRECT. PLEASE TYPE E, D, M, OR H.")
        p.race = race
        p.strength = race.base_strength
        p.dexterity = race.base_dexterity
        p.intelligence = BASE_INTELLIGENCE
        points = race.bonus_points

        # --- sex (2190-2240): purely cosmetic, but the pool can flip it
        while True:
            reply = self.ask("WHICH SEX TO YOU PREFER? ")[:1]
            if reply in ("M", "F"):
                p.male = reply == "M"
                break
            self.say(f"** CUTE {p.race_name}, REAL CUTE. TRY M OR F.")

        # --- attribute points (2250-2400)
        self.say()
        self.say(f"OK, {p.race_name}, YOU HAVE THE FOLLOWING ATTRIBUTES :")
        self.say(f"STRENGTH = {p.strength}  INTELLIGENCE = {p.intelligence}"
                 f"  DEXTERITY = {p.dexterity}")
        self.say(f"AND {points} OTHER POINTS TO ALLOCATE AS YOU WISH.")
        self.say()
        for stat in ("strength", "intelligence", "dexterity"):
            if points == 0:
                break
            add = self.ask_points(stat.upper(), points)
            setattr(p, stat, getattr(p, stat) + add)
            points -= add

        # --- armor (2410-2530): 10 GP per point of protection
        self.say(f"OK, {p.race_name}, YOU HAVE 60 GOLD PIECES (GP'S).")
        while True:
            self.say()
            self.say("THESE ARE THE TYPES OF ARMOR YOU CAN BUY :")
            self.say("PLATE<30> CHAINMAIL<20> LEATHER<10> NOTHING<0>")
            pick = self.choice()
            if pick in ("P", "C", "L", "N"):
                break
            self.say()
            self.say(f"** ARE YOU A {p.race_name} OR "
                     f"{self.rng.choice(list(Monster)).description}?")
        p.set_armor({"N": 0, "L": 1, "C": 2, "P": 3}[pick])
        p.gold -= p.armor * 10

        # --- weapon (2540-2660)
        self.say()
        self.say(f"OK, BOLD {p.race_name}, YOU HAVE {p.gold} GP'S LEFT.")
        while True:
            self.say()
            self.say("THESE ARE THE TYPES OF WEAPONS YOU CAN BUY :")
            self.say("SWORD<30> MACE<20> DAGGER<10> NOTHING<0>")
            pick = self.choice()
            if pick in ("S", "M", "D", "N"):
                break
            self.say()
            self.say(f"** IS YOUR IQ REALLY {p.intelligence}?")
        p.weapon = {"N": 0, "D": 1, "M": 2, "S": 3}[pick]
        p.gold -= p.weapon * 10

        # --- lamp (2670-2720)
        if p.gold >= 20:
            self.say()
            if self.yes_no("DO YOU WANT TO BUY A LAMP FOR 20 GP'S"):
                p.has_lamp = True
                p.gold -= 20

        # --- flares (2740-2850): 1 GP each
        self.say()
        if p.gold >= 1:
            self.say(f"OK, {p.race_name}, YOU HAVE {p.gold} GOLD PIECES LEFT.")
            self.say()
            while True:
                reply = self.ask("FLARES COST 1 GP EACH. HOW MANY DO YOU WANT? ")
                self.say()
                # FIX: BASIC did ASC(O$) here, which crashes on an empty reply.
                if not reply.isdigit():
                    self.say("** IF YOU DON'T WANT ANY, JUST TYPE 0 (ZERO).")
                    self.say()
                    continue
                n = int(reply)
                if n > p.gold:
                    self.say(f"** YOU CAN ONLY AFFORD {p.gold} .")
                    self.say()
                    continue
                p.flares += n
                p.gold -= n
                break
        p.pos = ENTRANCE

    def ask_points(self, stat: str, available: int) -> int:
        """BASIC 9880: how many of the remaining points go into one stat."""
        while True:
            reply = self.ask(f"HOW MANY POINTS DO YOU WISH TO ADD TO YOUR {stat}? ")
            self.say()
            if reply.isdigit() and int(reply) <= available:
                return int(reply)
            self.io.say("** ")   # BASIC prints "** " and re-asks on the same line

    # ======================================================== entering rooms

    def show_status(self) -> None:
        """BASIC 5920-5980."""
        p = self.p
        self.say()
        if not p.blind:
            self.say(self.location_line())
            self.say()
        self.say(f"STRENGTH = {p.strength}  INTELLIGENCE = {p.intelligence}"
                 f"  DEXTERITY = {p.dexterity}")
        self.say(f"TREASURES = {len(p.treasures)}  FLARES = {p.flares}"
                 f"  GOLD PIECES = {p.gold}")
        lamp = "  AND A LAMP" if p.has_lamp else ""
        self.say(f"WEAPON = {p.weapon_name}  ARMOR = {p.armor_name}{lamp}")

    def step(self, direction: str) -> None:
        """Move one room N/S/E/W, wrapping at the edges (BASIC 3900-3930)."""
        dx, dy = DIRECTIONS[direction]
        x, y, z = self.p.pos
        self.p.pos = (wrap(x + dx), wrap(y + dy), z)
        self.p.last_direction = direction

    def enter_room(self, teleported: bool = False) -> None:
        """React to the room you just arrived in (BASIC 5920-6200).

        Some rooms move you somewhere else (warp, sinkhole, fleeing a fight);
        when that happens we loop and enter the new room.
        """
        p = self.p
        while True:
            self.show_status()
            room = self.room_here()
            room.explored = True
            c = room.content
            self.say()
            self.say(f"HERE YOU FIND {c.description}.")

            if c is Feature.GOLD:
                p.gold += self.d(10)
                self.say(f"YOU NOW HAVE {p.gold}.")
                room.content = Feature.EMPTY
                return

            if c is Feature.FLARES:
                p.flares += self.d(5)
                self.say(f"YOU NOW HAVE {p.flares}.")
                room.content = Feature.EMPTY
                return

            if c is Feature.WARP:
                if p.pos == self.castle.orb_at:
                    if teleported:
                        self.found_orb()
                        return
                    # Walking into the Orb's warp just carries you on through
                    # in the same direction. Only teleporting in finds the Orb.
                    # (BASIC reused the last letter typed, which in practice
                    # is always a direction here; random is just a safety net.)
                    direction = p.last_direction or self.rng.choice("NSEW")
                    self.step(direction)
                else:
                    p.pos = self.castle.random_pos()
                teleported = False
                continue

            if c is Feature.SINKHOLE:
                x, y, z = p.pos
                p.pos = (x, y, wrap(z + 1))   # level 8 drops you back to level 1
                teleported = False
                continue

            if isinstance(c, Treasure):
                self.say()
                self.say("IT'S NOW YOURS!")
                p.treasures.add(c)
                room.content = Feature.EMPTY
                return

            if isinstance(c, Monster) or (c is Feature.VENDOR and p.vendors_angry):
                fled = self.combat(c)
            elif c is Feature.VENDOR:
                fled = self.vendor()
            else:
                return   # empty, stairs, pool, chest, book, crystal orb, entrance

            if fled is None:
                return
            self.step(fled)
            teleported = False

    def found_orb(self) -> None:
        p = self.p
        self.say()
        self.say("GREAT UNMITIGATED ZOT!")
        self.say()
        self.say("YOU JUST FOUND ***THE ORB OF ZOT***!")
        self.say()
        self.say("THE RUNESTAFF HAS DISAPPEARED!")
        p.has_runestaff = False
        p.has_orb = True
        self.castle.orb_at = None
        self.room_here().content = Feature.EMPTY

    # ========================================================== start of turn

    def start_of_turn(self) -> None:
        """Clock tick, curses, random flavor, treasure cures (BASIC 2920-3420)."""
        p = self.p
        p.turns += 1

        # Curses have no effect while you carry the Runestaff or the Orb.
        if not (p.has_runestaff or p.has_orb):
            if p.cursed_with(Curse.LETHARGY):
                p.turns += 1
            if p.cursed_with(Curse.LEECH):
                p.gold = max(0, p.gold - self.d(5))
            if p.cursed_with(Curse.FORGETFULNESS):
                self.castle[self.castle.random_pos()].explored = False
            # FIX: in this listing the curse pickup was skipped unless you were
            # already forgetful (line 2970 jumps past it), so curses could
            # never be caught. Standing in a curse's room now curses you.
            for curse, where in self.castle.curses.items():
                if where == p.pos:
                    p.curses.add(curse)

        if self.d(5) == 1:
            self.random_event()

        if p.blind and Treasure.OPAL_EYE in p.treasures:
            self.say()
            self.say(f"{Treasure.OPAL_EYE.title} CURES YOUR BLINDNESS!")
            p.blind = False
        if p.book_stuck and Treasure.BLUE_FLAME in p.treasures:
            self.say()
            self.say(f"{Treasure.BLUE_FLAME.title} DISSOLVES THE BOOK!")
            p.book_stuck = False

    def random_event(self) -> None:
        """BASIC 3070-3340. Blind players can't 'see' the bat (roll 1)."""
        roll = self.d(7) + (1 if self.p.blind else 0)
        if roll > 7:
            roll = 4
        if roll == 1:
            text = "SEE A BAT FLY BY!"
        elif roll == 2:
            text = "HEAR " + self.rng.choice(
                ["A SCREAM!", "FOOTSTEPS!", "A WUMPUS!", "THUNDER!"])
        elif roll == 3:
            text = "SNEEZED!"
        elif roll == 4:
            text = "STEPPED ON A FROG!"
        elif roll == 5:
            text = f"SMELL {self.random_creature()} FRYING!"
        elif roll == 6:
            text = "FEEL LIKE YOU'RE BEING WATCHED!"
        else:
            text = "HEAR FAINT RUSTLING NOISES!"
        self.say()
        self.say("YOU " + text)

    def random_creature(self) -> str:
        """C$(12+FNA(13)): any monster or a vendor."""
        return self.rng.choice([m.description for m in Monster] + ["A VENDOR"])

    # =============================================================== commands

    def do_command(self) -> None:
        self.say()
        raw = self.ask("ENTER YOUR COMMAND : ")
        if raw.startswith("DR"):
            return self.cmd_drink()
        cmd = raw[:1]
        if cmd in DIRECTIONS:
            return self.cmd_move(cmd)
        handlers = {
            "U": self.cmd_up, "D": self.cmd_down,
            "M": self.cmd_map, "F": self.cmd_flare, "L": self.cmd_lamp,
            "O": self.cmd_open, "G": self.cmd_gaze, "T": self.cmd_teleport,
            "Q": self.cmd_quit, "H": self.cmd_help,
        }
        handler = handlers.get(cmd)
        if handler is None:
            self.say()
            self.say(f"** SILLY {self.p.race_name}, THAT WASN'T A VALID COMMAND!")
            return
        handler()

    def cmd_move(self, direction: str) -> None:
        if direction == "N" and self.room_here().content is Feature.ENTRANCE:
            raise LeftCastle()
        self.step(direction)
        self.enter_room()

    def cmd_up(self) -> None:
        self._stairs(Feature.STAIRS_UP, -1, "UP")

    def cmd_down(self) -> None:
        self._stairs(Feature.STAIRS_DOWN, +1, "DOWN")

    def _stairs(self, needed: Feature, dz: int, word: str) -> None:
        if self.room_here().content is not needed:
            self.say()
            self.say(f"** THERE ARE NO STAIRS GOING {word} FROM HERE!")
            return
        x, y, z = self.p.pos
        self.p.pos = (x, y, z + dz)
        self.enter_room()

    def _blind_check(self) -> bool:
        if self.p.blind:
            self.say()
            self.say(f"** YOU CAN'T SEE ANYTHING, YOU DUMB {self.p.race_name}!")
        return self.p.blind

    def cmd_map(self) -> None:
        """BASIC 4100-4230."""
        if self._blind_check():
            return
        self.say()
        px, py, z = self.p.pos
        for x in range(1, SIZE + 1):
            cells = []
            for y in range(1, SIZE + 1):
                room = self.castle[(x, y, z)]
                sym = room.content.symbol if (room.explored or self.reveal_map) else "?"
                cells.append(f"<{sym}>  " if (x, y) == (px, py) else f" {sym}   ")
            self.say("".join(cells))
            self.say()
        self.say(self.location_line())

    def cmd_flare(self) -> None:
        """Light up the 3x3 block of rooms around you (BASIC 4260-4480)."""
        if self._blind_check():
            return
        if self.p.flares == 0:
            self.say("** HEY, BRIGHT ONE, YOU'RE OUT OF FLARES!")
            return
        self.say()
        self.p.flares -= 1
        px, py, z = self.p.pos
        for x in (px - 1, px, px + 1):
            cells = []
            for y in (py - 1, py, py + 1):
                room = self.castle[(wrap(x), wrap(y), z)]
                room.explored = True
                cells.append(f" {room.content.symbol}   ")
            self.say("".join(cells))
            self.say()
        self.say(self.location_line())

    def cmd_lamp(self) -> None:
        """Look into one adjacent room (BASIC 4520-4720)."""
        if self._blind_check():
            return
        if not self.p.has_lamp:
            self.say()
            self.say(f"** YOU DON'T HAVE A LAMP, {self.p.race_name}!")
            return
        self.say()
        direction = self.ask("WHERE DO YOU WANT TO SHINE THE LAMP (N,S,E,W)? ")[:1]
        if direction not in DIRECTIONS:
            self.say()
            self.say(f"** THAT'S NOT A DIRECTION, {self.p.race_name}!")
            return
        dx, dy = DIRECTIONS[direction]
        x, y, z = self.p.pos
        target = (wrap(x + dx), wrap(y + dy), z)
        room = self.castle[target]
        room.explored = True
        self.say()
        self.say(f"THE LAMP SHINES INTO ( {target[0]} , {target[1]} ) LEVEL {z} .")
        self.say()
        self.say(f"THERE YOU WILL FIND {room.content.description}.")

    def cmd_drink(self) -> None:
        """Magic pool (BASIC 4760-4940). Stat drops can kill you."""
        p = self.p
        if self.room_here().content is not Feature.POOL:
            self.say()
            self.say("** IF YOU WANT A DRINK, FIND A POOL!")
            return
        self.say()
        roll = self.d(8)
        if roll == 1:
            p.strength = p.capped(p.strength + self.d(3)); text = "FEEL STRONGER."
        elif roll == 2:
            p.strength -= self.d(3); text = "FEEL WEAKER."
        elif roll == 3:
            p.intelligence = p.capped(p.intelligence + self.d(3)); text = "FEEL SMARTER."
        elif roll == 4:
            p.intelligence -= self.d(3); text = "FEEL DUMBER."
        elif roll == 5:
            p.dexterity = p.capped(p.dexterity + self.d(3)); text = "FEEL NIMBLER."
        elif roll == 6:
            p.dexterity -= self.d(3); text = "FEEL CLUMSIER."
        elif roll == 7:
            p.race = self.rng.choice([r for r in Race if r is not p.race])
            text = f"BECOME {with_article(p.race_name)}."
        else:
            p.male = not p.male
            text = f"TURN INTO A {'MALE' if p.male else 'FEMALE'} {p.race_name}!"
        self.say("YOU TAKE A DRINK AND " + text)
        p.check_alive()

    def cmd_open(self) -> None:
        content = self.room_here().content
        if content is Feature.CHEST:
            self.say()
            self.say("YOU OPEN THE CHEST AND")
            self.open_chest()
        elif content is Feature.BOOK:
            self.say()
            self.say("YOU OPEN THE BOOK AND")
            self.open_book()
        else:
            self.say()
            self.say("** THE ONLY THING OPENED WAS YOUR BIG MOUTH!")

    def open_chest(self) -> None:
        """BASIC 5250-5380: 1/4 explodes, 1/4 gas, 1/2 gold."""
        p = self.p
        room = self.room_here()
        roll = self.d(4)
        if roll == 1:
            self.say("KABOOM! IT EXPLODES!!")
            for line in p.take_damage(self.d(6)):
                self.say(line)
            room.content = Feature.EMPTY
            p.check_alive()
        elif roll == 3:
            self.say("GAS!! YOU STAGGER FROM THE ROOM!")
            room.content = Feature.EMPTY
            p.turns += 20
            self.step(self.rng.choice("NSEW"))
            self.enter_room()
        else:
            gold = self.d(1000)
            self.say(f"FIND {gold} GOLD PIECES!")
            p.gold += gold
            room.content = Feature.EMPTY

    def open_book(self) -> None:
        """BASIC 5060-5230."""
        p = self.p
        roll = self.d(6)
        if roll == 1:
            self.say(f"FLASH! OH NO! YOU ARE NOW A BLIND {p.race_name}!")
            p.blind = True
        elif roll == 2:
            self.say("IT'S ANOTHER VOLUME OF ZOT'S POETRY! - YECH!!")
        elif roll == 3:
            # A 1980 joke: "PLAYBOY" becomes "PLAYHOBBIT", "PLAYDWARF", ...
            self.say(f"IT'S AN OLD COPY OF PLAY{self.rng.choice(list(Race)).name}!")
        elif roll == 4:
            self.say("IT'S A MANUAL OF DEXTERITY!")
            p.dexterity = 18
        elif roll == 5:
            self.say("IT'S A MANUAL OF STRENGTH!")
            p.strength = 18
        else:
            self.say("THE BOOK STICKS TO YOUR HANDS -")
            self.say("NOW YOU ARE UNABLE TO DRAW YOUR WEAPON!")
            p.book_stuck = True
        self.room_here().content = Feature.EMPTY

    def cmd_gaze(self) -> None:
        """Crystal orb visions (BASIC 5390-5640). The orb is not used up."""
        if self._blind_check():
            return
        if self.room_here().content is not Feature.CRYSTAL_ORB:
            self.say()
            self.say("** IT'S HARD TO GAZE WITHOUT AN ORB!")
            return
        self.say()
        p = self.p
        roll = self.d(6)
        if roll == 1:
            self.say("YOU SEE YOURSELF IN A BLOODY HEAP!")
            p.strength -= self.d(2)
            p.check_alive()
        elif roll == 2:
            self.say("YOU SEE YOURSELF DRINKING FROM A POOL AND BECOMING "
                     f"{self.random_creature()}!")
        elif roll == 3:
            self.say(f"YOU SEE {self.random_creature()} GAZING BACK AT YOU!")
        elif roll == 4:
            # A true vision of one random room anywhere in the castle.
            pos = self.castle.random_pos()
            room = self.castle[pos]
            room.explored = True
            self.say(f"YOU SEE {room.content.description} AT "
                     f"( {pos[0]} , {pos[1]} ) LEVEL {pos[2]} .")
        elif roll == 5:
            # Only 3 times in 8 is this the Orb's real location.
            pos = self.castle.random_pos()
            if self.d(8) < 4 and self.castle.orb_at:
                pos = self.castle.orb_at
            self.say(f"YOU SEE ***THE ORB OF ZOT*** AT "
                     f"( {pos[0]} , {pos[1]} ) LEVEL {pos[2]} !")
        else:
            self.say("YOU SEE A SOAP OPERA RERUN!")

    def cmd_teleport(self) -> None:
        """Runestaff teleport (BASIC 5650-5790). The only way to claim the Orb."""
        self.say()
        if not self.p.has_runestaff:
            self.say("** YOU CAN'T TELEPORT WITHOUT THE RUNESTAFF!")
            return
        x = self.ask_coordinate("X-COORDINATE")
        y = self.ask_coordinate("Y-COORDINATE")
        z = self.ask_coordinate("Z-COORDINATE")
        self.p.pos = (x, y, z)
        self.enter_room(teleported=True)

    def ask_coordinate(self, label: str) -> int:
        while True:
            self.say()
            reply = self.ask(f"{label}? ")
            if reply.isdigit() and 1 <= int(reply) <= SIZE:
                return int(reply)
            self.say()
            self.say("** TRY A NUMBER FROM 1 TO 8.")

    def cmd_quit(self) -> None:
        self.say()
        reply = self.ask("DO YOU REALLY WANT TO QUIT NOW? ")[:1]
        self.say()
        if reply == "Y":
            raise QuitGame()
        self.say("** THEN DON'T SAY THAT YOU DO!")

    def cmd_help(self) -> None:
        for line in (
            "",
            "*** WIZARD'S CASTLE COMMAND AND INFORMATION SUMMARY ***",
            "",
            "THE FOLLOWING COMMANDS ARE AVAILABLE :",
            "",
            "H/ELP     N/ORTH    S/OUTH    E/AST     W/EST     U/P",
            "D/OWN     DR/INK    M/AP      F/LARE    L/AMP     O/PEN",
            "G/AZE     T/ELEPORT Q/UIT",
            "",
            "THE CONTENTS OF ROOMS ARE AS FOLLOWS :",
            "",
            ". = EMPTY ROOM      B = BOOK            C = CHEST",
            "D = STAIRS DOWN     E = ENTRANCE/EXIT   F = FLARES",
            "G = GOLD PIECES     M = MONSTER         O = CRYSTAL ORB",
            "P = MAGIC POOL      S = SINKHOLE        T = TREASURE",
            "U = STAIRS UP       V = VENDOR          W = WARP/ORB",
            "? = UNEXPLORED",
            "",
            "THE BENEFITS OF HAVING TREASURES ARE :",
            "",
            "RUBY RED - AVOID LETHARGY     PALE PEARL - AVOID LEECH",
            "GREEN GEM - AVOID FORGETTING  OPAL EYE - CURES BLINDNESS",
            "BLUE FLAME - DISSOLVES BOOKS  NORN STONE - NO BENEFIT",
            "PALANTIR - NO BENEFIT         SILMARIL - NO BENEFIT",
            "",
        ):
            self.say(line)
        self.ask(f"PRESS RETURN WHEN READY TO RESUME, {self.p.race_name}.")

    # ================================================================= combat

    def combat(self, foe) -> str | None:
        """Fight a monster or an angry vendor (BASIC 7390-8730).

        Returns a direction letter if the player fled, else None.
        Raises PlayerDied if the player loses.

        Monster stats come from its rank (1 kobold .. 12 dragon, 13 vendor):
            damage per hit = 1 + rank // 2
            hit points     = rank + 2
        """
        p = self.p
        rank = VENDOR_RANK if foe is Feature.VENDOR else foe.value
        name = "VENDOR" if foe is Feature.VENDOR else foe.name
        fight = _Fight(foe=foe, name=name, damage=1 + rank // 2, hp=rank + 2)

        # Lethargic, blind or slow (DX below 2d9) players let the monster go first.
        monster_first = (p.cursed_with(Curse.LETHARGY) or p.blind
                         or p.dexterity < self.d(9) + self.d(9))

        while True:
            if not monster_first:
                result = self.player_combat_turn(fight)
                if result == "killed":
                    self.monster_killed(fight)
                    return None
                if result == "bribed":
                    return None
            monster_first = False

            self.monster_combat_turn(fight)
            if fight.retreating:
                return self.escape()

    def player_combat_turn(self, fight: "_Fight") -> str:
        """One player action. Returns 'killed', 'bribed' or 'done'."""
        p = self.p
        while True:
            self.say()
            self.say(f"YOU'RE FACING {with_article(fight.name)}!")
            self.say()
            self.say("YOU MAY ATTACK OR RETREAT.")
            if fight.first_round:
                self.say("YOU CAN ALSO ATTEMPT A BRIBE.")
            if p.intelligence > 14:
                self.say("YOU CAN ALSO CAST A SPELL.")
            self.say()
            self.say(f"YOUR STRENGTH IS {p.strength} AND YOUR DEXTERITY IS {p.dexterity} .")
            action = self.choice()

            if action == "A":
                return self.attack(fight)
            if action == "R":
                fight.retreating = True
                return "done"
            if action == "C":
                # FIX: BASIC line 7930 tested "IQ >= 15 OR first round", letting
                # anyone cast on round one even though the menu only offers
                # spells at IQ 15+. Spells now need IQ 15+, as advertised.
                if p.intelligence < 15:
                    self.say()
                    self.say("** YOU CAN'T CAST A SPELL NOW!")
                    continue
                result = self.cast_spell(fight)
                if result is None:
                    continue
                return result
            if action == "B" and fight.first_round:
                return self.bribe(fight)
            self.say()
            self.say("** CHOOSE ONE OF THE OPTIONS LISTED.")

    def attack(self, fight: "_Fight") -> str:
        p = self.p
        if p.weapon == 0:
            self.say()
            self.say(f"** POUNDING ON {with_article(fight.name)} WON'T HURT IT!")
            return "done"
        if p.book_stuck:
            self.say()
            self.say("** YOU CAN'T BEAT IT TO DEATH WITH A BOOK!")
            return "done"
        if p.dexterity < self.d(20) + (3 if p.blind else 0):
            self.say()
            self.say("YOU MISSED, TOO BAD!")
            return "done"
        self.say()
        self.say(f"YOU HIT THE EVIL {fight.name}!")
        fight.hp -= p.weapon
        # Gargoyles and dragons are hard enough to break your weapon (1 in 8).
        if fight.foe in (Monster.GARGOYLE, Monster.DRAGON) and self.d(8) == 1:
            self.say()
            self.say(f"OH NO! YOUR {p.weapon_name} BROKE!")
            p.weapon = 0
        return "killed" if fight.hp <= 0 else "done"

    def cast_spell(self, fight: "_Fight") -> str | None:
        """Returns 'killed'/'done', or None to show the menu again."""
        p = self.p
        self.say()
        spell = self.ask("WHICH SPELL (WEB, FIREBALL, DEATHSPELL)? ")[:1]
        self.say()
        if spell == "W":
            # Costs 1 ST; the monster is stuck for 2-9 of its turns.
            p.strength -= 1
            fight.web = self.d(8) + 1
            p.check_alive()
            return "done"
        if spell == "F":
            # Costs 1 ST and 1 IQ; does 2-14 damage.
            dmg = self.d(7) + self.d(7)
            p.strength -= 1
            p.intelligence -= 1
            p.check_alive()
            self.say(f"IT DOES {dmg} POINTS WORTH OF DAMAGE.")
            self.say()
            fight.hp -= dmg
            return "killed" if fight.hp <= 0 else "done"
        if spell == "D":
            # Kills the monster outright, unless your IQ < 16..19, then it kills you.
            if p.intelligence < self.d(4) + 15:
                self.say("DEATH . . . YOURS!")
                p.intelligence = 0
                p.check_alive()
            self.say("DEATH . . . HIS!")
            return "killed"
        self.say()
        self.say("** TRY ONE OF THE OPTIONS GIVEN.")
        return None

    def bribe(self, fight: "_Fight") -> str:
        p = self.p
        if not p.treasures:
            self.say()
            self.say("ALL I WANT IS YOUR LIFE!")
            return "done"
        wanted = self.rng.choice(sorted(p.treasures, key=lambda t: t.value))
        self.say()
        if not self.yes_no(f"I WANT {wanted.title}. WILL YOU GIVE IT TO ME"):
            return "done"
        p.treasures.discard(wanted)
        self.say()
        self.say("OK, JUST DON'T TELL ANYONE ELSE.")
        if fight.foe is Feature.VENDOR:
            p.vendors_angry = False   # bribing a vendor calms them all down
        return "bribed"

    def monster_combat_turn(self, fight: "_Fight") -> None:
        """BASIC 8420-8620."""
        p = self.p
        fight.first_round = False
        if fight.web > 0:
            fight.web -= 1
            if fight.web == 0:
                self.say()
                self.say("THE WEB JUST BROKE!")
        if fight.web > 0:
            self.say()
            self.say(f"THE {fight.name} IS STUCK AND CAN'T ATTACK NOW!")
            return
        self.say()
        self.say(f"THE {fight.name} ATTACKS!")
        # To dodge, DX must beat 3d7 (+3 if blind).
        if p.dexterity < self.d(7) + self.d(7) + self.d(7) + (3 if p.blind else 0):
            self.say()
            self.say("OUCH! HE HIT YOU!")
            for line in p.take_damage(fight.damage):
                self.say(line)
            p.check_alive()
        else:
            self.say()
            self.say("WHAT LUCK, HE MISSED YOU!")

    def escape(self) -> str:
        self.say()
        self.say("YOU HAVE ESCAPED!")
        self.say()
        while True:
            d = self.ask("DO YOU WANT TO GO NORTH, SOUTH, EAST, OR WEST? ")[:1]
            if d in DIRECTIONS:
                return d
            self.say()
            self.say(f"** DON'T PRESS YOUR LUCK, {self.p.race_name}!")
            self.say()

    def monster_killed(self, fight: "_Fight") -> None:
        """BASIC 7740-7900 and 9630-9760."""
        p = self.p
        desc = with_article(fight.name)
        self.say()
        self.say(f"{desc} LIES DEAD AT YOUR FEET!")
        if p.last_meal <= p.turns - 60:
            self.say()
            self.say(f"YOU SPEND AN HOUR EATING {desc} {self.rng.choice(MEALS)}.")
            p.last_meal = p.turns

        if p.pos == self.castle.runestaff_at:
            self.say()
            self.say("GREAT ZOT! YOU'VE FOUND THE RUNESTAFF!")
            self.castle.runestaff_at = None
            p.has_runestaff = True
        elif fight.foe is Feature.VENDOR:
            self.say()
            self.say("YOU GET ALL HIS WARES :")
            self.say("PLATE ARMOR")
            p.set_armor(3)
            self.say("A SWORD")
            p.weapon = 3
            self.say("A STRENGTH POTION")
            p.strength = p.capped(p.strength + self.d(6))
            self.say("AN INTELLIGENCE POTION")
            p.intelligence = p.capped(p.intelligence + self.d(6))
            self.say("A DEXTERITY POTION")
            p.dexterity = p.capped(p.dexterity + self.d(6))
            if not p.has_lamp:
                self.say("A LAMP")
                p.has_lamp = True

        gold = self.d(1000)
        self.say()
        self.say(f"YOU NOW GET HIS HOARD OF {gold} GP'S")
        p.gold += gold
        self.room_here().content = Feature.EMPTY

    # ================================================================= vendor

    def vendor(self) -> str | None:
        """Trade with, attack, or ignore a vendor (BASIC 6200-7380)."""
        p = self.p
        while True:
            self.say()
            self.say("YOU MAY TRADE WITH, ATTACK, OR IGNORE THE VENDOR.")
            pick = self.choice()
            if pick == "I":
                return None
            if pick == "A":
                p.vendors_angry = True    # every vendor in the castle, from now on
                self.say()
                self.say("YOU'LL BE SORRY THAT YOU DID THAT!")
                return self.combat(Feature.VENDOR)
            if pick == "T":
                break
            self.say()
            self.say(f"** NICE SHOT, {p.race_name}!")

        # Sell treasures. Offer for each is random, up to index*1500 GP.
        for t in Treasure:
            offer = self.d(t.value * 1500)
            if t in p.treasures:
                self.say()
                if self.yes_no(f"DO YOU WANT TO SELL {t.title} FOR {offer} GP'S"):
                    p.treasures.discard(t)
                    p.gold += offer

        if p.gold < 1000:
            self.say()
            self.say(f"YOU'RE TOO POOR TO TRADE, {p.race_name}.")
            return None

        if p.gold >= 1250:
            self.say()
            self.say(f"OK, {p.race_name}, YOU HAVE {p.gold} GP'S AND {p.armor_name} ARMOR.")
            p_armor = self.shop("ARMOR", ARMORS, "NLCP", [
                "** YOU HAVEN'T GOT THAT MUCH CASH ON HAND!",
                "** YOU CAN'T AFFORD PLATE ARMOR!"],
                "** DON'T BE SILLY. CHOOSE A SELECTION.")
            if p_armor:
                p.set_armor(p_armor)

        if p.gold >= 1250:
            self.say()
            self.say(f"YOU HAVE {p.gold} GP'S LEFT WITH {p.weapon_name} IN HAND.")
            p_weapon = self.shop("WEAPON", WEAPONS, "NDMS", [
                "** SORRY SIR, I'M AFRAID I DON'T GIVE CREDIT!",
                "** YOUR DUNGEON EXPRESS CARD - YOU LEFT HOME WITHOUT IT!"],
                "** TRY CHOOSING A SELECTION!")
            if p_weapon:
                p.weapon = p_weapon

        # Potions: 1000 GP each, +1..6, capped at 18. Repeat until "no".
        for stat in ("strength", "intelligence", "dexterity"):
            while p.gold >= 1000:
                self.say()
                if not self.yes_no(
                        f"DO YOU WANT TO BUY A POTION OF {stat.upper()} FOR 1000 GP'S"):
                    break
                p.gold -= 1000
                setattr(p, stat, p.capped(getattr(p, stat) + self.d(6)))
                self.say()
                self.say(f"YOUR {stat.upper()} IS NOW {getattr(p, stat)} .")

        if p.gold >= 1000 and not p.has_lamp:
            self.say()
            if self.yes_no("DO YOU WANT TO BUY A LAMP FOR 1000 GP'S"):
                p.gold -= 1000
                p.has_lamp = True
                self.say()
                self.say("IT'S GUARANTEED TO OUTLIVE YOU!")
        return None

    def shop(self, kind: str, names: list[str], letters: str,
             too_poor: list[str], silly: str) -> int:
        """Armor/weapon counter. Prices 1250/1500/2000 for levels 1/2/3.

        Returns the level bought (0 = nothing).
        """
        p = self.p
        prices = [0, 1250, 1500, 2000]
        while True:
            self.say()
            self.say(f"THESE ARE THE TYPES OF {kind} YOU CAN BUY :")
            menu = [f"{names[i] if i else 'NOTHING'}<{prices[i]}>"
                    for i in range(4) if p.gold >= prices[i]]
            self.say(" ".join(menu))
            pick = self.choice()
            self.say()
            if pick not in letters or not pick:
                self.say()
                self.say(silly)
                continue
            level = letters.index(pick)
            if p.gold < prices[level]:
                self.say(too_poor[0] if level == 2 else too_poor[1])
                continue
            p.gold -= prices[level]
            return level

    # ============================================================== game over

    def final_report(self, outcome: str) -> bool:
        """BASIC 8840-9360. Returns True if the player wants another game."""
        p = self.p
        if outcome == "died":
            self.say("\a")
            self.stars()
            self.say(f"A NOBLE EFFORT, OH FORMERLY LIVING {p.race_name}!")
            self.say()
            causes = [n for n, v in (("STRENGTH", p.strength),
                                     ("INTELLIGENCE", p.intelligence),
                                     ("DEXTERITY", p.dexterity)) if v < 1]
            for cause in causes:
                self.say(f"YOU DIED DUE TO LACK OF {cause}.")
            self.say()
            self.say("AT THE TIME YOU DIED, YOU HAD :")
        elif outcome == "left" and p.has_orb:
            self.say()
            self.say("YOU LEFT THE CASTLE WITH THE ORB OF ZOT.")
            self.say()
            self.say()
            self.say("AN INCREDIBLY GLORIOUS VICTORY!!")
            self.say()
            self.say("IN ADDITION, YOU GOT OUT WITH THE FOLLOWING :")
            self.say("YOUR MISERABLE LIFE!")
        else:
            if outcome == "left":
                self.say()
                self.say("YOU LEFT THE CASTLE WITHOUT THE ORB OF ZOT.")
                self.say()
            self.say()
            self.say("A LESS THAN AWE-INSPIRING DEFEAT.")
            self.say()
            self.say("WHEN YOU LEFT THE CASTLE, YOU HAD :")
            self.say("YOUR MISERABLE LIFE!")

        for t in sorted(p.treasures, key=lambda t: t.value):
            self.say(t.title)
        lamp = " AND A LAMP" if p.has_lamp else ""
        self.say(f"{p.weapon_name} AND {p.armor_name}{lamp}")
        self.say(f"YOU ALSO HAD {p.flares} FLARES AND {p.gold} GOLD PIECES")
        if p.has_runestaff:
            self.say("AND THE RUNESTAFF")
        self.say()
        self.say(f"AND IT TOOK YOU {p.turns} TURNS!")
        self.say()

        again = self.yes_no("ARE YOU FOOLISH ENOUGH TO WANT TO PLAY AGAIN")
        self.say()
        if again:
            self.say(f"SOME {p.race_name}S NEVER LEARN!")
            self.say()
            self.say("PLEASE BE PATIENT WHILE THE CASTLE IS RESTOCKED.")
            self.say()
        else:
            self.say(f"MAYBE DUMB {p.race_name} IS NOT SO DUMB AFTER ALL!")
            self.say()
        return again


class _Fight:
    """State for one fight. BASIC: Q1 damage, Q2 hp, Q3 round, WC web."""

    def __init__(self, foe, name: str, damage: int, hp: int):
        self.foe = foe
        self.name = name
        self.damage = damage
        self.hp = hp
        self.first_round = True
        self.web = 0
        self.retreating = False
