# cipher-hunt

Can a historical cipher be read by assigning one letter to each symbol?
**[hsolve](solver/src/main.rs)** searches for that kind of key, allowing several
symbols to stand for the same letter (homophonic substitution). The Python
tools help test the answer against known texts and investigate manuscripts in
the [DECODE database](https://de-crypt.org/decrypt-web/RecordsList) (DECRYPT project).

The distinction matters: a code for a whole word breaks the solver's assumption.
In the [DECODE study](#decode-results-december-2026), none of the 18 apparent
letter ciphers yielded a correct solution. You can try the solver on a cipher
with a known answer without a DECODE account.

## Try a known answer

From the repository root, use Rust with Cargo, Python 3, uv, Bash and curl.
This example downloads one English book (Project Gutenberg #1342, *Pride and
Prejudice*) and reserves its last 5% for testing. All generated files stay
under the ignored `data/` and `solver/target/` directories.

```sh
cargo build --release --manifest-path solver/Cargo.toml
mkdir -p data/demo
printf '%s\n' '{"en":[{"id":1342}]}' > data/demo/books.json
bash src/fetch_books.sh data/demo/books.json data/demo/corpora
uv run --with numpy -- python src/build_lm.py data/demo/corpora data/demo/lm
```

Generate a 500-letter message with 60 available symbols and random seed 42.
Give the solver only the model and ciphertext, then check its answer:

```sh
python3 src/synth.py data/demo/lm/en.heldout.txt 500 60 42 data/demo/sample
solver/target/release/hsolve --lm data/demo/lm/en.nglm \
  --cipher data/demo/sample.cipher --restarts 20 --iters 1000000 \
  --out data/demo/result.json
python3 src/check.py data/demo/sample.truth data/demo/result.json
```

| Check output | How to read it |
| --- | --- |
| `accuracy` | Fraction of letters matching the hidden answer. |
| `ngram` | How well the best reading fits the model's five-letter sequences. |
| `restarts-agree` | Fraction of letters matching the best reading in each of the top runs. The first value compares the winner to itself, so look at the others. |

Each restart uses simulated annealing to search symbol-to-letter keys,
scoring five-letter sequences plus a letter entropy term. For an unknown
message, agreement across independent runs is more useful than a high score
alone. It still takes historical evidence to confirm a reading.

## Try your own ciphertext

Assign each distinct symbol an integer from 0 to `k-1` and separate IDs
with whitespace. Use `-1` to skip a symbol such as a known word code.
For example, `0 1 2 0 -1 3` repeats the first symbol in position four and
leaves a gap in position five. The solver renders that gap as `?`.

```sh
solver/target/release/hsolve --lm data/demo/lm/en.nglm --cipher my.cipher --restarts 20 --iters 1000000
```

Without `--out`, the solver prints JSON. Read `best.plaintext` for the
candidate message and `best.key` for the letter assigned to each symbol ID.

### Build the historical language models

Save the Project Gutenberg CSV catalog as `data/catalog/pg_catalog.csv`
(create the directory first). The picker selects up to 14 public-domain
books per language by authors born in 1480–1780, with at most two per author.
The downloader spaces requests one second apart. Check for `MISSING` books
before training.

```sh
python3 src/pick_books.py data/catalog/pg_catalog.csv data/catalog/picked.json
bash src/fetch_books.sh data/catalog/picked.json data/corpora
uv run --with numpy -- python src/build_lm.py data/corpora data/lm
```

Choose the model by language, for example `--lm data/lm/fr.nglm` for French.
The other selections are Spanish (`es`), Italian (`it`), Latin (`la`),
German (`de`), English (`en`), Dutch (`nl`) and Portuguese (`pt`).
Training removes accents and spaces and merges J into I and V into U,
leaving 24 letters. [bench.py](src/bench.py) runs synthetic benchmarks.

## Work with DECODE records

**Research use only.** The holding archive must grant permission before
you redistribute or publish material. Cite DECODE and the archival shelfmarks
in publications. New accounts need document access from the DECODE team.

The [client](src/decode.py) uses the Bitwarden CLI on a Unix-like system.
With the vault unlocked, set `BW_ITEM` to the item ID for your DECODE login.
List documents first, then fetch one transcription:

```sh
python3 -I src/decode.py list --bw-item "$BW_ITEM"
python3 -I src/decode.py fetch --bw-item "$BW_ITEM" --categories transc --limit 1
```

The client downloads transcriptions, keys and deciphered texts one at a
time into `data/decode/docs/`. Local books, models, records and results
under `data/` stay out of Git.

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
  before calling a result new.

## Synthetic results (December 2026)

About 98-100% of letters right when each symbol appears roughly five or more
times (French 200 symbols / 45 homophones, Spanish 300 / 60 with 5% of words
replaced by codes, German 400 / 60, Dutch 500 / 70). Below that it often fails
(Italian 400 / 80, French 600 / 120 with 8% codes), and Latin is weaker because
its training text is smaller. The score alone does not identify the language;
agreement between restarts is the more reliable signal.

## License

[MIT](LICENSE). This covers the code only; DECODE's material and the
manuscripts it reproduces are under their own terms (see [Work with DECODE records](#work-with-decode-records)).
