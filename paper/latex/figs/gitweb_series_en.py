"""Part A (unico): gitweb_series.py with English labels."""
from __future__ import annotations

from gitweb_series import draw

EN = {"bare": "bare model", "first": "Kairos 0.1.1\n(green by luck)", "fact": "first cure:\nthe fact added to the judge",
      "rule": "the rule in the code:\ncommands must be tried", "count": "{passed} of {n}",
      "passed": "run passed", "failed": "run failed"}

draw(EN, __file__)
