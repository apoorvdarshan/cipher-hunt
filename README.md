# cipher-hunt

Tools for trying to read unsolved historical ciphers from the
[DECODE database](https://de-crypt.org/decrypt-web/RecordsList) (DECRYPT project).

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
- `src/decode.py`: DECODE client. Logs in with a DECODE account (read from
  Bitwarden), lists documents and downloads transcriptions, keys and deciphered
  texts one at a time. New accounts can't open documents until the DECODE team
  grants access. DECODE's terms: research use only; the material may not be
  redistributed or published without permission from the archive that holds
  each manuscript; credit DECODE and the archival shelfmarks in publications.

Data (books, models, DECODE files, results) lives in `data/`, which is not
committed.

## Build and run

```sh
cargo build --release --manifest-path solver/Cargo.toml
python3 src/pick_books.py data/catalog/pg_catalog.csv data/catalog/picked.json
bash src/fetch_books.sh data/catalog/picked.json data/corpora
uv run --with numpy -- python src/build_lm.py data/corpora data/lm
solver/target/release/hsolve --lm data/lm/fr.nglm --cipher my.cipher --restarts 20 --iters 1000000
python3 -I src/decode.py list --bw-item <bitwarden item id>
python3 -I src/decode.py fetch --bw-item <bitwarden item id> --categories transc
```

A cipher file is whitespace-separated symbol ids (0..k-1); `-1` marks a symbol
to skip, such as a code that stands for a whole word.

## Synthetic results (December 2026)

About 98-100% of letters right when each symbol appears roughly five or more
times (French 200 symbols / 45 homophones, Spanish 300 / 60 with 5% of words
replaced by codes, German 400 / 60, Dutch 500 / 70). Below that it often fails
(Italian 400 / 80, French 600 / 120 with 8% codes), and Latin is weaker because
its training text is smaller. The score alone does not identify the language;
agreement between restarts is the more reliable signal.