"""Run the whole site locally with fake processing and a fake Paystack: python3 tests/dev_server.py"""
import sys, threading
sys.path.insert(0, ".")
import uvicorn
from backend.webapp import create_app, run_job, run_render
from backend.accounts import Accounts, Paystack
from pipeline.process import process
from tests.synth import song
from tests.test_pipeline import as_stems

stems = as_stems(song(bpm=76)[0])
stems.pop("loop", None)  # stems-only, like the live site for now
store, data = {}, "/tmp/stemloop_dev"


class FakePaystack(Paystack):
    """Checkout goes straight back to the site, already paid."""
    def __init__(self):
        super().__init__("sk_test_local")
        self.paid = set()

    def initialize(self, email, amount, reference, callback_url, metadata):
        self.paid.add((reference, amount))
        sep = "&" if "?" in callback_url else "?"
        return f"{callback_url}{sep}trxref={reference}&reference={reference}"

    def verify(self, reference):
        for ref, amount in self.paid:
            if ref == reference:
                return {"status": "success", "amount": amount, "currency": "GHS", "reference": reference}
        return {"status": "abandoned"}


def spawn(jid):
    fn = lambda src, out, prog: process(src, out, stems=stems, progress=prog)
    threading.Thread(target=run_job, args=(data, store, jid, fn), daemon=True).start()

def spawn_render(kind, job_id, params):
    threading.Thread(target=run_render, args=(data, store, kind, job_id, params), daemon=True).start()


app = create_app(data, store, spawn, site_dir="app/dist", daily_limit=50,
                 accounts=Accounts({}), paystack=FakePaystack(), spawn_render=spawn_render)
if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8765, log_level="warning")
