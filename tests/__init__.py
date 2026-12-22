"""Point the app at a throwaway database before any test imports it."""

import os
import tempfile

os.environ["OUTREACH_DB"] = os.path.join(tempfile.mkdtemp(), "test.db")
