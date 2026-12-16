"""Solve an invented dispatch using only generated training material."""
import itertools
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def dispatches():
    actions = ("Send the maps", "Send a note", "Send the tea", "Send the nets")
    places = ("the coast", "the stone gate", "the inn", "the east gate")
    times = ("at noon", "at ten", "soon", "at night")
    for action, place, time in itertools.product(actions, places, times):
        yield f"{action} to {place} {time}."


def main():
    # Reserve every fifth combination for the challenge. The model only sees
    # the remaining combinations, repeated to meet build_lm's minimum length.
    sentences = list(dispatches())
    test = "".join(sentences[::5])
    training = "\n".join(s for i, s in enumerate(sentences) if i % 5)
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        corpus = work / "corpora" / "en"
        corpus.mkdir(parents=True)
        (corpus / "train.txt").write_text((training + "\n") * 5)
        (work / "test.txt").write_text("".join(c for c in test.upper() if c.isalpha()))

        def script(name, *args):
            subprocess.run([sys.executable, ROOT / "src" / name, *args],
                           cwd=work, check=True, stdout=subprocess.DEVNULL)

        script("build_lm.py", "corpora", "models")
        script("synth.py", "test.txt", "320", "18", "31", "message")
        result = subprocess.check_output([
            ROOT / "solver/target/release/hsolve", "--lm", "models/en.nglm",
            "--cipher", "message.cipher", "--seed", "42", "--threads", "2",
            "--restarts", "12", "--iters", "80000", "--ent", "0.3", "--t0", "12",
        ], cwd=work)
        guess = json.loads(result)["best"]["plaintext"]
        truth = (work / "message.truth").read_text()
        hits = sum(a == b for a, b in zip(guess, truth))
        print("Symbols:  ", " ".join((work / "message.cipher").read_text().split()[:16]))
        print("Recovered:", guess[:64])
        print("Expected: ", truth[:64])
        print(f"Matched:   {hits}/{len(truth)} letters")


if __name__ == "__main__":
    main()