import os
import tempfile

H = os.path.dirname(os.path.abspath(__file__))
R = os.path.dirname(H)
W = os.environ.get("HARNESS_WORK", os.path.join(tempfile.gettempdir(), "cluster-upgrades-harness"))
os.makedirs(W, exist_ok=True)
HBIN = os.path.join(W, "hbin")
