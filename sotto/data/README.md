`common-en.txt`: the 30,000 most frequent English words, most frequent first, from
[wordfreq](https://github.com/rspeer/wordfreq) by Robyn Speer. The data is CC BY-SA 4.0, which may be
used in GPLv3 projects. LibreWispr uses it to tell everyday words from the ones that are special to you.

`names-en.txt`: first names, and a few surnames, that are among those words and mean nothing else in English. Written by
hand for LibreWispr. "Mark", "Grace" and "Frank" aren't in it, because "mark", "grace" and "frank" are words too.

`sample.wav`: six seconds of English for timing the speech models, see [docs/models.md](../../docs/models.md). Nobody's voice: made for LibreWispr with
[Kokoro](https://huggingface.co/hexgrad/Kokoro-82M) (Apache 2.0), and free to use like the rest of LibreWispr.
