from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

_spec = spec_from_file_location('gap_bridge', Path(__file__).resolve().parents[1] / 'gap' / 'acceptance.py')
_bridge = module_from_spec(_spec)
_spec.loader.exec_module(_bridge)
for _name in ('APP', 'OUT', 'BASE', 'adb', 'api', 'back', 'dom', 'find', 'hide_keyboard', 'predicate', 'send', 'shell', 'tap', 'text'):
    globals()[_name] = getattr(_bridge, _name)
