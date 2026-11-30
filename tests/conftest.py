import os
import sys
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

# spotipy es una dependencia de tools.py; los tests no la necesitan de verdad.
try:  # pragma: no cover
    import spotipy  # noqa: F401
except ImportError:  # pragma: no cover
    spotipy_stub = types.ModuleType("spotipy")
    spotipy_stub.Spotify = object
    oauth_stub = types.ModuleType("spotipy.oauth2")
    oauth_stub.SpotifyOAuth = object
    spotipy_stub.oauth2 = oauth_stub
    sys.modules["spotipy"] = spotipy_stub
    sys.modules["spotipy.oauth2"] = oauth_stub

import pytest  # noqa: E402

from services import confirmation  # noqa: E402


@pytest.fixture(autouse=True)
def _clean_pending():
    confirmation.clear_pending()
    confirmation.pop_last_card()
    yield
    confirmation.clear_pending()
    confirmation.pop_last_card()
