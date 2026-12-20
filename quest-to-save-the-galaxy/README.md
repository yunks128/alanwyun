# Quest to Save the Galaxy

Fly Nova's comet ship from planet to planet and beat the raiders with your crystal sword.

Every level starts in space: fly through the asteroids and enemy fighters to the
next planet. Then you land, and every raider on the planet has to be beaten before
you can fly on. Swing your crystal sword at the right moment and it knocks thrown
swords and lightning straight back at whoever sent them.

There are **50 levels**. Level 50 is **the Raider Fortress**, where **the Raider King** waits.

**Play in the browser:** https://alanwyun.com/quest-to-save-the-galaxy/

## Controls

| | Key | Action |
| --- | --- | --- |
| In space | Arrow keys | fly |
| | Space | fire your lasers (hold it to keep firing) |
| On a planet | Left / Right | run |
| | Up | jump |
| | Down | drop down through a ledge |
| | Space | swing your crystal sword |
| | P / Esc | pause |

## The planets

The planets go round in this order: Dustora, Frostara, Fernwild, Murkmire, Cloudreach,
Stormdeep and Emberfall - then back to Dustora with tougher raiders.

| Levels | What changes |
| --- | --- |
| 1+ | Raiders with crystal swords - watch for the **!** and strike first |
| 2+ | enemy fighters shoot at you in space |
| 3+ | Raiders who throw their crystal sword - swing to knock it back |
| 4+ | gaps in the ground - falling in costs one health |
| 8+ | Raiders who shoot lightning - swing to send it back |
| 14+ | big raiders with giant swords who take several hits |
| 20+ | fast raiders who leap at you |
| 50 | the Raider Fortress and the Raider King |

Each level has more raiders, and they get a little faster and tougher.

## The Raider King

The Raider King has a big health bar and blocks some of your swings. Hit him right after he
attacks. He can:

- swing his crystal sword two or three times in a row
- throw his crystal sword - knock it back at him to stun him and hit him hard
- send a shock wave along the floor - jump over it or stand on a ledge
- when he is down to half health, leap at you and land with a shock wave - jump over it

## Health and lives

You have 5 health and 3 lives. The raiders sometimes drop a green orb that gives one
health back, and every 10th planet you free gives you an extra life (up to 5).

## Points

| | |
| --- | --- |
| asteroid | 10 |
| enemy fighter | 25 |
| knocking something back | 10 |
| raider | 50 to 150 |
| planet freed | 100 times the level |
| the Raider King | 5000 |

## Rankings

When the game ends you type a name and the score joins a ranking shared by every
player (the same online database the other games use). The top scores also show on
https://alanwyun.com. The database rules are in `firebase-rules.json` in the top folder.

## Run on your computer

```
pip install -r requirements.txt
python save_the_galaxy.py
```
