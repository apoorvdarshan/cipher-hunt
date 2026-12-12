"""Compare a solver result with the true plaintext: share of letters right."""
import json
import sys

truth = open(sys.argv[1]).read().strip()
res = json.load(open(sys.argv[2]))
pt = res["best"]["plaintext"]
ok = sum(1 for a, b in zip(truth, pt) if a == b)
agree = [round(r["agree"], 2) for r in res["runs"][:6]]
print(f"accuracy {ok / len(truth):.1%}  ngram {res['best']['ngram']:.2f}  restarts-agree {agree}  | {pt[:60]}")