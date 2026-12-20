# Jedi Journey

Fly Luke's starfighter from planet to planet and beat the Sith with your lightsaber.

Every level starts in space: fly through the asteroids and enemy fighters to the
next planet. Then you land, and every Sith on the planet has to be beaten before
you can fly on. Swing your lightsaber at the right moment and it knocks thrown
sabers and force lightning straight back at whoever sent them.

There are **50 levels**. Level 50 is **the Death Star**, where **Darth Vader** waits.

**Play in the browser:** https://alanwyun.com/jedi-journey/

## Controls

| | Key | Action |
| --- | --- | --- |
| In space | Arrow keys | fly |
| | Space | fire your lasers (hold it to keep firing) |
| On a planet | Left / Right | run |
| | Up | jump |
| | Down | drop down through a ledge |
| | Space | swing your lightsaber |
| | P / Esc | pause |

## The planets

The planets go round in this order: Tatooine, Hoth, Endor, Dagobah, Bespin,
Kamino and Mustafar - then back to Tatooine with tougher Sith.

| Levels | What changes |
| --- | --- |
| 1+ | Sith with red lightsabers - watch for the **!** and strike first |
| 2+ | enemy fighters shoot at you in space |
| 3+ | Sith who throw their lightsaber - swing to knock it back |
| 4+ | gaps in the ground - falling in costs one health |
| 8+ | Sith who shoot force lightning - swing to send it back |
| 14+ | big Sith with double-bladed sabers who take several hits |
| 20+ | fast Sith assassins who leap at you |
| 50 | the Death Star and Darth Vader |

Each level has more Sith, and they get a little faster and tougher.

## Darth Vader

Vader has a big health bar and blocks some of your swings. Hit him right after he
attacks. He can:

- swing his lightsaber two or three times in a row
- throw his lightsaber - knock it back at him to stun him and hit him hard
- send a force push along the floor - jump over it or stand on a ledge
- when he is down to half health, leap at you and land with a shock wave - jump over it

## Health and lives

You have 5 health and 3 lives. The Sith sometimes drop a green orb that gives one
health back, and every 10th planet you free gives you an extra life (up to 5).

## Points

| | |
| --- | --- |
| asteroid | 10 |
| enemy fighter | 25 |
| knocking something back | 10 |
| Sith | 50 to 150 |
| planet freed | 100 times the level |
| Darth Vader | 5000 |

## Rankings

When the game ends you type a name and the score joins a ranking shared by every
player (the same online database the other games use). The top scores also show on
https://alanwyun.com. The database rules are in `firebase-rules.json` in the top folder.

## Run on your computer

```
pip install -r requirements.txt
python jedi_journey.py
```
