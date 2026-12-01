# Bundled music credits

All tracks are **CC0 1.0 (public domain dedication)**: they may be copied,
modified and redistributed, including inside this repository. Source:
[Träne – Space Ambient EP (2005)](https://archive.org/details/trane-space-ambient),
Internet Archive item `trane-space-ambient`.

| File | Track | Author | Licence | Source |
|---|---|---|---|---|
| `traene-01-atmosphere.ogg` | Atmosphere | Träne | CC0 1.0 | https://archive.org/details/trane-space-ambient |
| `traene-02-unendlichkeit.ogg` | Unendlichkeit | Träne | CC0 1.0 | https://archive.org/details/trane-space-ambient |
| `traene-03-vorspann.ogg` | Vorspann | Träne | CC0 1.0 | https://archive.org/details/trane-space-ambient |

Licence text: https://creativecommons.org/publicdomain/zero/1.0/

## Re-encoding

The originals are VBR MP3. They were re-encoded for this app with:

```
ffmpeg -i <track>.mp3 -af loudnorm=I=-18:TP=-3:LRA=11 \
       -ac 1 -ar 44100 -c:a libvorbis -b:a 80k <track>.ogg
```

Mono 80 kbps Vorbis keeps each track near 1.5 MB while staying transparent
enough for a background bed. Loudness is normalised so the shuffle does not
jump in volume between tracks.

## Replacing them

Drop your own `.ogg` / `.mp3` / `.flac` / `.wav` files in this folder and add a
row above. Only CC0 or equivalently permissive licences belong here: a public
repository redistributes these files, which many "free download" music licences
forbid. Users who want their own music should point the `music_dir` setting at
a folder instead of adding files here.
