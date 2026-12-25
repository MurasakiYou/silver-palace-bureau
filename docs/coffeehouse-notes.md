# Coffeehouse bot: how it works

The bot (`automation/tasks/coffee.py`, shipped as `coffee-bot.exe`) plays the Coffeehouse's **Peak Service**
mini-game the way a player does: it reads the screen and sends ordinary mouse clicks and key presses. It does not read
or write game memory, hook the game or touch game files.

These are the facts it is built on, measured from recordings of the mini-game at 2560×1440.

## How the game works (from the video)

**Menu.** Coffeehouse → tabs *Standard Service* (7 stages, 3 star goals each) and *Peak Service* → Start.
Playing is free. Free Time (226/300) is only spent when claiming rewards.

**Run.** Peak: a 0:45 timer, and each served order adds +2 s or +3 s. One sample run lasted 1:26:
21 orders, rating 4302. Standard stage: a fixed 4:00 timer. "Time's Up" leads to *Service Complete*
(rating, orders, time), then "press anywhere", then Items obtained `8/8` with −/+, and the buttons
*Skip and Exit*, *Try Again* and *Claim Rewards (Cost 16)*. Claiming 8 cost 16 Free Time (226 → 210)
and paid 16000. After that come *Exit* and *Try Again*.

**Orders.** These sit at the top left: a customer portrait plus 1–4 icons, always in this order:
- bean: always present. Fruity (orange), Liquor-Flavoured (blue) or Woody (green)
- optional cup: Small, Medium or Large
- optional base: Milk, Ice Cubes or Hot Water
- optional syrup: Classic Vanilla (blue label), Aromatic Hazelnut (yellow) or Amber Caramel (red)
- optional Coffee Float

There is at most one item per category, and the biggest order seen was bean + cup + syrup + float.
Peak shows one live order at a time; a second row appears only while the previous one is being served.
The same order can repeat back to back. The Standard stage showed two live orders at once.

**Making a drink.** Each step has a tile panel on the right. Tiles are picked with the mouse, and
Next is **Space** (the glyph on the button).
1. *Step 1 Coffee Beans & Cups*: click a bean tile, plus a cup tile if the order has a cup. Then Space.
2. *Step 2 Select Ingredients*: click a base, syrup and float tile as needed. Then Space, even when
   nothing was picked.
3. *Tamping* (seen only in the Standard stage): a vertical "Adjust Temperature" bar with a notch about
   a third of the way down. Holding Space (the button glyph is Space) fills the bar from the bottom.
   Releasing at the notch scores *Great* or *Perfect*. The fill took about 1.5 s to reach the notch.
4. *Froth the Milk* (Coffee Float orders): the outer bronze band is wider than the bright
   scoring zone. Track the arrow against the inner gold strip, estimate its position about
   13 ms ahead, and tap Space once near the centre. Suppress repeat input during the animation.
   The helper reads just the meter and no longer writes images or CSV samples during play.

After the last step the drink goes to the matching order: the row flashes gold, then shows
"This is delicious!" with 3 thumbs, the score rises and the timer gets its bonus.
**A wrong drink is thrown away**: at 0:13 Fruity alone was made for a Fruity + Hazelnut order, and
nothing was scored.
Score per order grows with drink size and a streak bonus. Every one of the last 11 orders paid 270.
A human player's pace was about 4.1 s per order, and most of each order is camera animation.

## Screen positions (fractions of the client area, 16:9)

| What | Where |
|---|---|
| Order row 1 / row 2, icon centres | y 0.25 / 0.40; x 0.105, 0.157, 0.210, 0.262 (portrait x 0.052) |
| Step 1 tiles | x 0.784 / 0.859 / 0.935; beans y 0.257, cups y 0.467 |
| Step 2 tiles | base y 0.257, syrup y 0.467 (same x); float (0.784, 0.677) |
| Next button | (0.858, 0.917), or Space |
| Timer / score | top centre (0.44–0.56, 0.02–0.09) / top right (0.90–0.98, 0.03–0.08) |
| Mini-game bar | x 0.666, y 0.26–0.735; froth arrow x 0.647; ring icon (0.721, 0.736); big button (0.898, 0.83) |

## How the bot plays

From anywhere in the game it opens the main menu, takes City Affairs → Recreational Pursuits → Coffeehouse →
Fast Travel, steers to the counter by the floating marker and presses F. It then plays Peak Service and claims the
run's chests (as many as keep Free Time at or above your floor; it lowers the count with "−" and checks the count shown
before claiming), then presses Try Again, until Free Time is at the floor. It ends on the Coffeehouse menu.

- Each chest costs 2 Free Time and pays 2,000 at any score, so speed only changes how many chests one run holds.
- Pacing is human-like: curved mouse glides, a random spot inside each tile, short pauses and the odd hesitation
  (`--pace 0` is the fastest mode).
- It only acts while the game is in front. Start brings the game forward immediately. Moving the mouse pauses play until
  it has been still for 0.35 seconds. After switching apps, automatic refocus requires 30 seconds of inactivity.
- Safety stops are logged with a reason: an unknown screen gets Esc at most 8 times; repeating a route step a 4th time
  means it is lost; a chest-count mismatch claims nothing. Snapshots of unknown screens go to the log folder.

Run from source (elevated, like the game):

```powershell
python -m automation.tasks.coffee --start-enabled --floor 0 --log-dir .\coffee-logs
```

`--dry-run` logs the actions instead of sending them; F8 pauses, F9 quits.

## Simplified Chinese (experimental)

Start in the open world with Fast Travel available. The route follows 城中动向 → 万能事务 → 咖啡工坊 → 快速移动.
The helper looks for the cup icon at the counter. If the route stalls, open 峰值营业 manually.
The Free Time floor still applies when claiming rewards.

The Chinese matcher rescales small regions from the 2560×1440 reference frame to the 1920×1080 template space.
It maps hits back to the reference frame before sending input. On a missed transition to the second panel,
the helper compares the ticket with the visible ingredient tiles before advancing.

The UI template archive and ingredient matching logic come from
[Gloaming02/silverpalace-auto v1.0.20](https://github.com/Gloaming02/silverpalace-auto/tree/v1.0.20/coffee).

## Startup and settlement

Model loading overlaps navigation. During preparation the helper captures only the right panel
when checking tile selection. On the reward screen it reads the chest count and Free Time as
single lines, with a high-contrast pass and a detector fallback. Two fresh frames must agree
before a claim. The helper checks the resulting balance before retrying Peak Service and stops
if it cannot establish the counters after several attempts.
