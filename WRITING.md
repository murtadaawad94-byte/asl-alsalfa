# Writing an episode (for Claude)

**Since 30 December 2026 the owner asked for longer episodes told as stories.** Older instructions that say 9 or 10
scenes, 80 to 97 words or `P.check(board, 85)` are out of date: write 16 to 20 scenes and 170 to 210 words, and check
with `P.check(board, 160)`. Copy the long episodes (021 to 023 and later long ones), not the short ones.

Each episode is one file, `channels/asl/episodes/NNN-slug.json`. Follow the rules in `channels/asl/channel.json`
and copy the shape of the newest long episodes (021 to 023, and later ones). Episodes before `first_episode` in channel.json are the old
teaching style: they stay saved, but are never made or posted by themselves, and are not examples to copy.

## The style (since 30 December 2026): told like a story at night, so people watch to the end

- **The first 3 seconds decide everything.** Scene 1 is at most 8 words and drops the viewer straight into the most
  shocking moment: the discovery, the danger, the end. Good: «مَنَارَةٌ مُطْفَأَة... وَثَلَاثَةُ حُرَّاسٍ اخْتَفَوْا.»
  «إِذَا سَأَلَكَ غَرِيبٌ عَنْ ثِيَابِهِ لَيْلاً... احْذَرْ جَوَابَك.» Bad: a school question, «هل تعلم», an introduction,
  the name of the topic first.
- **A storyteller, not a teacher.** Talk to the viewer (أنت، تخيّل، لو كنت هناك). In each scene show one concrete
  thing they can see or hear. No lists, no labels such as «الدليل الأول» or «الرواية الأولى», no summary, no lesson.
- **Never let them stop.** Every scene raises a question or the danger, and every 2 or 3 scenes a cliffhanger line:
  «لَكِنَّ هَذَا لَمْ يَكُنْ أَغْرَبَ شَيْء...». `...` is a dramatic pause just before a reveal (once per scene at most).
- **The strangest fact comes last**, in the last two scenes. The last line comes back to the hook or asks the viewer one
  direct question that makes them comment.
- **About 2 to 2.5 minutes:** 16 to 20 scenes, 170 to 210 words, never past 2:50 (Shorts end at 3 minutes).
- **Few dates and names.** Story first. The voice (`Fenrir`) starts low and close and builds; tense music; theme `night`.
- **Never the same shape twice in a row** (YouTube does not pay for repeated content). Shapes to rotate: start at the
  end and go back; the last day; one detail nobody noticed; you are the one who finds it; a countdown of clues; the
  legend, then the truth. Mix Iraq and the Arab world with the rest of the world.
- **Pictures: at least 7 scenes in 10 are real** (`image` from Wikimedia Commons, or `map`); at most 3 are `anim`.
- **True and safe:** facts only from sources that were opened and read, linked in `sources`. A legend is called a
  legend. No recent murders, no blood or gory details, no living people, no politics, sects or religious disputes.
- Every episode file carries the channel's `voice_style` (from `channel.json` "style").

A scene looks like this:

```json
{
  "narration": "بَنَاهَا الْمَلِكُ أُورْنَمُّو، نَحْوَ سَنَةِ أَلْفَيْنِ وَمِئَةٍ قَبْلَ الْمِيلَاد.",
  "headline": "2100 قبل الميلاد",
  "keywords": ["أورنمو"],
  "image": {"file": "File:Ancient ziggurat at Ali Air Base Iraq 2005.jpg", "focus": [0.5, 0.45], "move": "in"}
}
```

or, for a place or a journey:

```json
  "map": {"places": [{"name": "سمرقند", "lat": 39.65, "lon": 66.96}, {"name": "بغداد", "lat": 33.31, "lon": 44.36}], "route": true}
```

- `image.mode`: `fill` (the photo fills the screen and the camera moves across it; for wide photos of places) or
  `frame` (the whole picture on a card over a blurred copy; for paintings, manuscripts, coins, objects and small
  pictures). Without it the program decides.
- `image.focus`: the point of interest, `[across, down]` from 0 to 1. The camera stays around it.
- `image.move`: `left`, `right`, `in` or `out`. Vary it.
- A headline that is a year or a number of 3 or 4 digits, with at most 3 words (`1952`, `2100 قبل الميلاد`), is
  shown big and counts up, with a deep sound. Other headlines appear at the top right.
- The end card (the channel's name, tomorrow's story and a follow button) is added by the program.

## Finding pictures

Pictures come only from Wikimedia Commons, which allows reuse; the author and licence of each one are added to
the end of the post text automatically (not shown on screen). Choose a picture that shows exactly what the narration says.
Never a photo of a living person.

Your own computer cannot reach Wikimedia, but GitHub can. On the branch `claude-preview` (create it from `main`
if it does not exist, and never merge its `preview` folder into `main`):

1. Write `preview/queries.json`, for example
   `{"011_zig": "en:Ziggurat of Ur", "011_cat": "cat:Ziggurat of Ur"}`.
   `en:Title` lists the pictures of that Wikipedia article, `cat:Name` a Commons category, and a list gives exact
   files. Plain words use Commons search, which is often "too busy" for GitHub, so prefer the first two.
2. Push the branch. The workflow "Claude preview" makes contact sheets with numbered pictures, their size and
   licence, and pushes them to the branch `claude-preview-out` (`pictures/*.jpg` and `pictures/found.json`).
   Read them with `git fetch origin claude-preview-out` and `git archive`.
3. Put the chosen file names into the episode. To see the finished look without spending voice, write the episode
   numbers into `preview/episodes.txt` and push again: silent test videos appear on the same output branch.

## Animations (at most 3 scenes in 10)

An `anim` scene draws clean line icons in the colours of the look (Tabler outline icons, `assets/icons`). Kinds:
`focus` (one icon, a text and a sub-text), `count` (one icon and a number that counts up), `compare` (two items),
`steps` and `timeline` (2 to 5 items), `mix` (ingredients, the last one is the result). Examples are in `reel/anim.py`.

```json
  "anim": {"kind": "focus", "items": [{"icon": "skull", "text": "ضربة واحدة", "sub": "في مؤخرة الرأس"}]}
```

## Checking

```
python -c "import json; from reel import project as P; P.check(json.load(open('PATH', encoding='utf-8')), 160)"
```

Any line starting with `note:` must be fixed: too long, a missing picture or map, a wrong map place, a wrong
mode or move, or a keyword that is not in the narration.
