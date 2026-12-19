"""Run the whole site locally with fake (synthetic-stem) processing: python3 tests/dev_server.py"""
import sys, threading
sys.path.insert(0, ".")
import uvicorn
from backend.webapp import create_app, run_job
from pipeline.process import process
from tests.synth import song

from tests.test_pipeline import as_stems
stems = as_stems(song(bpm=76)[0])
store, data = {}, "/tmp/stemloop_dev"

def spawn(jid):
    fn = lambda src, out, prog: process(src, out, stems=stems, progress=prog)
    threading.Thread(target=run_job, args=(data, store, jid, fn), daemon=True).start()

app = create_app(data, store, spawn, site_dir="app/dist", daily_limit=50)
if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8765, log_level="warning")
