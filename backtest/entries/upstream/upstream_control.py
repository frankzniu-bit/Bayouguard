"""Control: swap each upstream list for close gauges on OTHER bayous. If these help as much, the gain is shared rain, not travelling water."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[2]))
import replay, entry, upstream_try
OTHER = {
    "08068800": ["08072760", "08072730", "08068325"], "08069000": ["08075900", "08068325", "08076180"],
    "08073700": ["08074810"], "08074000": ["08074500", "08075000"], "08074500": ["08074540", "08074000", "08076500"],
    "08074810": ["08073600", "08075400"], "08075000": ["08074000", "08075400", "08074540"], "08075500": ["08074540"],
    "08075900": ["08069000"], "08076000": ["08076180", "08076500"], "08076700": ["08074540", "08075500", "08069000"],
}
upstream_try.H, upstream_try.R = replay.load("dev")
entry.UPSTREAM.update(OTHER)
upstream_try.run("final_other_bayous")
