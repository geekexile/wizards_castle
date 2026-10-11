# The Wizard's Castle: Python port

A port of `WIZARD.BAS` (Joseph R. Power's 1980 *Recreational Computing* game,
as distributed on the International PC Owners "2039-A" disk) to modern Python.
Same castle, same rules, same messages, no GOTOs.

## Running it

Needs Python 3.10 or newer. Nothing to install.

```
python play.py                 # normal game
python play.py --seed 1234     # same castle every time (handy for testing)
python play.py --reveal-map    # map shows every room, like the IPCO listing did
python -m unittest discover tests
```

## Where things live

| File | What it holds | BASIC lines |
|---|---|---|
| `wizards_castle/data.py` | Room types, monsters, treasures, curses, races, weapon/armor names | DATA 9470-9580 |
| `wizards_castle/castle.py` | The 8x8x8 map and how it is stocked | 1520-2010, 9590 |
| `wizards_castle/player.py` | The adventurer's stats and inventory; armor damage | 8740-8830 |
| `wizards_castle/game.py` | Character creation, turn loop, commands, combat, vendor, ending | everything else |
| `tests/test_game.py` | Layout checks, armor math, scripted win, 3,000 random-input games | |

`game.py` starts with a note on how the BASIC GOTO structure maps onto the
Python methods. The short version:

| BASIC | Python |
|---|---|
| `GOTO 5920` (show status, react to room) | `enter_room()` |
| `GOTO 2920` (next turn) | the `while True` loop in `play()` calling `start_of_turn()` and `do_command()` |
| `GOTO 8840` / `8960` / `9080` (death / exit / quit) | `PlayerDied` / `LeftCastle` / `QuitGame` exceptions |
| room code + 100 = unexplored | `Room.explored` |
| `L(FND(Z))`, the flat 512-cell array | `castle[(x, y, z)]` |

## Variable decoder

| BASIC | Python | | BASIC | Python |
|---|---|---|---|---|
| `ST IQ DX` | `strength intelligence dexterity` | | `RF OF` | `has_runestaff has_orb` |
| `RC SX` | `race male` | | `BL BF` | `blind book_stuck` |
| `GP FL` | `gold flares` | | `VF` | `vendors_angry` |
| `WV AV AH` | `weapon armor armor_hp` | | `T` / `H` | `turns` / `last_meal` |
| `LF` | `has_lamp` | | `C(n,1..4)` | `castle.curses`, `player.curses` |
| `T(1..8)`, `TC` | `treasures` (a set) | | `R(1..3)`, `O(1..3)` | `castle.runestaff_at`, `castle.orb_at` |
| `Q1 Q2 Q3 WC` (combat) | `_Fight.damage hp first_round web` | | `FNA(n)` | `self.d(n)` |
| `FNB()` | `wrap()` | | `FNC()` | `Player.capped()` |

## The rules, in one place

These were scattered across the listing; useful when reading the code.

- **Castle:** 8 levels of 8x8, edges wrap. Each level has one of each of the 12 monsters, 3 each of pool/chest/gold/flares/warp/sinkhole/crystal orb/book, 3 vendors, and 2 stairs to the next level. 8 treasures and 3 curses are spread over random levels. One extra monster carries the Runestaff. One extra warp is the Orb of Zot.
- **Races:** strength = 2 + 2n, dexterity = 14 - 2n (hobbit n=1 .. dwarf n=4); IQ starts at 8. Everyone gets 8 extra points except hobbits, who get 4.
- **Monsters:** rank 1 (kobold) to 12 (dragon), vendor 13. Hit points = rank + 2, damage per hit = 1 + rank/2.
- **Who swings first:** the monster, if you're blind, lethargic, or your DX is below 2d9.
- **You hit** if DX ≥ 1d20 (+3 if blind). Damage = weapon value (dagger 1, mace 2, sword 3). Gargoyles and dragons break your weapon 1 time in 8.
- **It hits** if your DX < 3d7 (+3 if blind). Armor absorbs up to its value (1/2/3) per hit and has 7x that in durability.
- **Spells (IQ 15+):** Web costs 1 ST and holds the monster 2-9 turns. Fireball costs 1 ST + 1 IQ and does 2-14. Deathspell kills it unless your IQ is below 16-19, in which case it kills you.
- **The win:** kill the Runestaff carrier, teleport (T) directly onto the Orb's warp, then walk out north from the entrance. Walking into the Orb's warp just carries you through it.
- **Curses** don't affect you while holding the Runestaff or Orb, and each is blocked by one treasure (Ruby Red, Pale Pearl, Green Gem).

## Quirks and bugs found in this listing

Kept as-is (they're how the game actually played):

1. **Hobbits get 4 bonus points, not 12.** Line 2150 is `OT=OT+4*(RC=1)`. Microsoft BASIC's "true" is -1, so this subtracts. Possibly the author's intent was the reverse; the code is ambiguous, so the port keeps what the BASIC really did.
2. **"IT'S AN OLD COPY OF PLAYHOBBIT!"** That's the 1980 joke (Playboy), not a bug.
3. **Help screen garbage.** Line 3590 prints `CHR$(27);"E"`, the Heath H19 terminal's clear-screen code, left over from the Heath port. On an IBM PC it prints an arrow and an E.
4. **Bribe-able vendors.** Bribing an angry vendor calms *every* vendor in the castle.
5. `MC`, the `KEY OFF`/`WIDTH 80` setup, and the `SAMP$`/`CHAIN "SAMPLES"` lines are IPCO disk-menu plumbing and were dropped.

Fixed (each marked `# FIX:` in the code):

1. **Curses could never trigger.** Line 2970 jumps past the curse pickup unless you're *already* forgetful, which you can't be until you pick up a curse. Lethargy, the leech and forgetfulness were dead code. Restored.
2. **Spells on round one at any IQ.** Line 7930 tests `IQ >= 15 OR Q3 <= 1`, so anyone could cast in the first round even though the menu only offers spells at IQ 15+. Now IQ 15+ only, as the menu says.
3. **Full map visible.** Line 4150 strips the "unexplored" marker for every room, so `M` showed the whole level (its own comment says `LET Q=34 TO HIDE ROOMS`). The original game showed `?`. Default restored; `--reveal-map` brings back the IPCO behavior.
4. **Pressing Enter at a number prompt crashed.** `ASC("")` is an "Illegal function call" in GW-BASIC (lines 2800, 9920).
5. **Curses and the Orb could overlap.** The BASIC could place the Runestaff monster or the Orb on top of a curse room, silently deleting that curse. Curse rooms are now kept empty.

## About the extra bytes at the end of WIZARD.BAS

The original file ends with a Ctrl-Z (`0x1A`, the DOS end-of-file marker), then 18 more bytes: `N` + CRLF + `10160 PRINT "YO`.

- Those 18 bytes are an exact copy of the bytes 128 positions earlier in the same file (the tail of line 10150's `RETURN` and the start of line 10160).
- The file is exactly 27,520 bytes = 215 blocks of 128.

That's the fingerprint of a 128-byte block transfer (XMODEM from a BBS, or a CP/M-heritage copy tool): the last block got padded out to 128 bytes with whatever was still in the buffer from the previous block. GW-BASIC stops reading at the Ctrl-Z, so the junk was never loaded or run. It's harmless, plain text, and not a sign of tampering or damage. `WIZARD_CLEAN.BAS` is the same file with the padding removed (it still ends in Ctrl-Z, as DOS-era tools expect). The original is untouched.
