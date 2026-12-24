# Writing an episode (for Claude)

Each episode is one file, `channels/asl/episodes/NNN-slug.json`. Follow the rules in `channels/asl/channel.json`
and copy the shape of the newest episodes. A scene looks like this:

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

Pictures come only from Wikimedia Commons, which allows reuse; the author and licence of each one are shown on
screen and added to the post text automatically. Choose a picture that shows exactly what the narration says.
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

## Checking

```
python -c "import json; from reel import project as P; P.check(json.load(open('PATH', encoding='utf-8')), 90)"
```

Any line starting with `note:` must be fixed: too long, a missing picture or map, a wrong map place, a wrong
mode or move, or a keyword that is not in the narration.
