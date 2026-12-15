# Steal a Cat

Sneak up the flying platforms, grab the cats and carry them back to your house.

Every cat sits on a high platform with knights guarding it. Climb up the smaller
platforms, take out the guards with your sword and run into the cat to pick it up.
Then bring it down to your house on the ground. You can carry a whole stack of cats on
your head - every extra cat you bring home in one trip is worth a bonus - but if you
get caught, they all run back to their platforms.

- Your sword takes out a guard in one hit, but **one hit from a guard's sword gets you too**.
  Guards raise their sword (watch for the **!**) when you get close, so strike first.
- **Spikes** on the ground, and on some platforms later on, get you if you touch them. Jump over them.
- You only have **3 lives** for the whole game.
- Each level is a climb from your house on the ground up into the sky, with the screen scrolling up as you go. There are **100 levels**, and each one is taller, with more cats and tougher guards:

| Levels | What changes |
| --- | --- |
| 1-4 | one cat, one guard |
| every 4 levels | one more cat (25 cats by level 100) |
| 10+ | some cats have two guards |
| 12+ | some platforms fly up and down - wait for one to come down, hop on and ride it up |
| 30+ | some platforms have spikes in the middle |
| 40+ | every cat has two guards (sometimes three from level 70) |

The yellow arrow at the top or bottom of the screen points to the nearest cat (or home, once
you have picked up every cat), and the map on the right shows the whole climb.

**Play in the browser:** https://alanwyun.com/steal-a-cat/

## Controls

| Key | Action |
| --- | --- |
| Left / Right | run |
| Up | jump |
| Down | drop down through a platform |
| Space | swing your sword |
| P / Esc | pause |

## Points

| | |
| --- | --- |
| guard | 25 |
| cat brought home | 100, plus 50 for every extra cat in the same trip |
| level cleared | 50 times the level |

## Rankings

When the game ends you type a name and the score joins a ranking shared by every
player (the same online database the other games use). The top scores also show on
https://alanwyun.com. The database rules are in `firebase-rules.json` in the top folder.

## Run on your computer

```
pip install -r requirements.txt
python steal_a_cat.py
```
