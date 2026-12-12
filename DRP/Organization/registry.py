"""Module registry.

Every DRP module (core or business) describes itself once with register_module().
The database catalog (Organization.Module) is synced from here after each migrate,
so a new module can be added without touching the core system:

    register_module(ModuleDef(key='crm', name='CRM', requires=('sales',)))

`requires`     hard dependencies: the module cannot be enabled without them.
`enhanced_by`  soft dependencies: the module works alone, but its full workflow
               needs these (for example Production with Inventory).
"""
from dataclasses import dataclass, field

_MODULES = {}


@dataclass(frozen=True)
class ModuleDef:
    key: str
    name: str
    description: str = ''
    icon: str = 'box'
    sort_order: int = 100
    is_core: bool = False
    requires: tuple = field(default_factory=tuple)
    enhanced_by: tuple = field(default_factory=tuple)


def register_module(definition):
    _MODULES[definition.key] = definition


def get_registered_modules():
    return sorted(_MODULES.values(), key=lambda m: (m.sort_order, m.key))
