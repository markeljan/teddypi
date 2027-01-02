"""Google's quick decisions for a program on another computer, so that the key stays on Teddy: a question on each line of the input, an
answer on each line of the output. Ends when the input does."""
import json
import sys
import threading

from teddypi.mind import models

ROUTE, writing = models.Route("gemini", "gemini-decision-2"), threading.Lock()


def one(line: str) -> None:
    q = json.loads(line)
    try:
        got = models.decide(q["about"], q["questions"], timeout=q["timeout"], by=ROUTE)
    except Exception as e:
        got = {"failed": str(e)[:200]}
    with writing:
        print(json.dumps({"id": q["id"], "got": got}), flush=True)


models.ready("decide")
print(json.dumps({"id": 0, "got": {}}), flush=True)
for line in sys.stdin:
    threading.Thread(target=one, args=(line,), daemon=True).start()
