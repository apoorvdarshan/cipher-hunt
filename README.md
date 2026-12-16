# cipher-hunt

Can you recover a message when several numbers stand for the same letter?
**hsolve** tries different keys and scores the resulting text by how often
sequences of five letters occur in the target language.

## Try a dispatch

With [Rust and Cargo](https://rustup.rs/), [uv](https://docs.astral.sh/uv/) and Git installed:

```sh
git clone https://github.com/apoorvdarshan/cipher-hunt.git
cd cipher-hunt
cargo build --release --locked --manifest-path solver/Cargo.toml
uv run --with numpy -- python src/demo.py
```

The demo invents short dispatches, sets aside every fifth one, then trains
on the rest. It enciphers 320 letters from the reserved messages and compares
the solver's best guess with the original. Example run (prefixes only):

```text
Symbols:   1 17 5 0 6 14 17 12 8 3 1 7 16 9 14 4
Recovered: SENDTHEMAPSTOTHECOASTATNOONSENDTHEMAPSTOTHESTONEGATEATTENSENDTHE
Expected:  SENDTHEMAPSTOTHECOASTATNOONSENDTHEMAPSTOTHESTONEGATEATTENSENDTHE
Matched:   320/320 letters
```

Read the opening as **“Send the maps to the coast at noon.”** The two E’s
in SEND THE have different symbols (17 and 14). This deliberately small
vocabulary makes a useful sanity check. Historical ciphers can also encode
whole words, omit spaces or insert meaningless symbols.

The demo uses temporary files and needs no archive account or book downloads.
The score is a match count for this example only.

## Research tools

- `solver/`: `hsolve`, a homophonic substitution solver in Rust. Simulated
  annealing over symbol-to-letter keys, scored with 5-gram letter statistics
  plus an entropy term. Runs many independent restarts; when they agree on the
  same plaintext, that is the main sign of a real solution.
- `src/pick_books.py`, `src/fetch_books.sh`, `src/build_lm.py`: build 5-gram
  models for French, Spanish, Italian, Latin, German, English, Dutch and
  Portuguese from public-domain Project Gutenberg books by authors born
  1480-1780. Text is reduced to 24 letters (I/J and U/V merged, no spaces).
- `src/synth.py`, `src/bench.py`, `src/check.py`: synthetic ciphers with known
  answers, for testing.
- `src/transcription.py`: parses DECODE transcription files: cipher symbols,
  `<PLAINTEXT>` answers and `<CLEARTEXT>` passages, and the ways numbers are
  written ("2 0 8 . 6 3", "4 5 2  1 9 0 7", "12.305.77,").
- `src/eval_decode.py`: runs `hsolve` on solved DECODE ciphers whose
  transcriptions carry the answer inline and scores the output against it.
- `src/digits.py`: checks for digit ciphers (one- and two-digit codes with no
  separators) against the inline answers.
- `src/pallotto.py`: reads the nuncio Pallotto's letters (BAV Barb.lat 6956 and
  6960, 1628-1629) with the key Biermann and Bosback recovered in 2018.
- `src/decode_images.py`: indexes DECODE's images (the image list cannot be
  filtered by record) and downloads the photos of chosen records. Same account,
  pacing and terms as `src/decode.py`.
- `src/decode.py`: [DECODE](https://de-crypt.org/decrypt-web/RecordsList) client. Logs in with a DECODE account (read from
  Bitwarden), lists documents and downloads transcriptions, keys and deciphered
  texts one at a time. New accounts can't open documents until the DECODE team
  grants access. DECODE's terms: research use only; the material may not be
  redistributed or published without permission from the archive that holds
  each manuscript; credit DECODE and the archival shelfmarks in publications.

Data (books, models, DECODE files, results) lives in `data/`, which is not
committed.

## Train on books

Save the [Project Gutenberg catalog](https://www.gutenberg.org/cache/epub/feeds/pg_catalog.csv)
as `data/catalog/pg_catalog.csv` first. These commands download books and
build local models. The demo above skips this step.

```sh
python3 src/pick_books.py data/catalog/pg_catalog.csv data/catalog/picked.json
bash src/fetch_books.sh data/catalog/picked.json data/corpora
uv run --with numpy -- python src/build_lm.py data/corpora data/lm
```

## Solve your own cipher

A cipher file is whitespace-separated symbol IDs (0 to k−1). Use `-1` to
skip a symbol, such as a code for a whole word. With a French model:

```sh
solver/target/release/hsolve --lm data/lm/fr.nglm --cipher my.cipher --restarts 20 --iters 1000000
```

Look for `best.plaintext` in the JSON output. Compare the `agree` values
across runs before trusting the reading. Agreement alone cannot verify a key.

<details>
<summary>Optional: fetch research material with authorized DECODE access</summary>

Use a Bitwarden item containing your DECODE login. Keep credentials and
research files local. Review the access terms above before downloading.

```sh
python3 -I src/decode.py list --bw-item "$DECODE_ITEM_ID"
python3 -I src/decode.py fetch --bw-item "$DECODE_ITEM_ID" --categories transc
```

</details>

## DECODE results (December 2026)

- Of 266 solved or partly solved records whose transcriptions include the
  answer, 102 are code books (two or more letters per code), 125 are digit
  streams without separators, 21 are in between, and 18 looked like letter
  ciphers. `hsolve` read none of the 18 correctly; the ones checked were code
  books or mixed systems once their number formats were parsed.
- The 2018 Pallotto key reads 87 of the 88 Pallotto letters that DECODE lists
  as unsolved (85-97% of codes known). Others published these readings in
  2026, and the 1629 contents were printed in 1897; DECODE's status is out of
  date.
- Other projects are working through DECODE's unsolved list (for example
  https://cyphersolver.com/writeups.html), so check them
  before calling a result new. Also check [Cryptiana](https://cryptiana.web.fc2.com/code/unsolved.htm)
  and Zenodo. For example, Mark Vladimir Prizmic published
  [readings of R2180, R2181 and R2182](https://doi.org/10.5281/zenodo.25113297)
  on 12 December 2026.

## Synthetic results (December 2026)

About 98-100% of letters right when each symbol appears roughly five or more
times (French 200 symbols / 45 homophones, Spanish 300 / 60 with 5% of words
replaced by codes, German 400 / 60, Dutch 500 / 70). Below that it often fails
(Italian 400 / 80, French 600 / 120 with 8% codes), and Latin is weaker because
its training text is smaller. The score alone does not identify the language;
agreement between restarts is the more reliable signal.

## License

MIT (see `LICENSE`). This covers the code only; DECODE's material and the
manuscripts it reproduces are under their own terms (see `src/decode.py` above).
