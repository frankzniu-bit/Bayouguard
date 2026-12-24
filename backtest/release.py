"""Copy what the web service needs, and nothing else, into a folder to deploy.
  python release.py FOLDER      uses the approved champion
Run it again after `loop.py approve`; never edit the copy by hand."""
import shutil, sys
from pathlib import Path
import loop

FILES = ["service.py", "test_service.py", "shadow.py", "loop.py", "replay.py", "race.py", "hindsight.py", "fetch.py", "build.py", "champion.json",
         "entries/boosted_all/entry.py", "entries/boosted_all/boosted_all_features.py"]
version = loop.champion()
FILES += [f"data/models/{version}/{f}" for f in ("model.pkl", "card.json")]
out = Path(sys.argv[1])
for f in FILES:
    (out / f).parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(loop.HERE / f, out / f)
print("released", version, "to", out, f"{sum((out / f).stat().st_size for f in FILES) / 1e6:.1f} MB")
