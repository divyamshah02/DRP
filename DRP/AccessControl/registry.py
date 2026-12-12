"""Permission registry.

A permission code is "<module>.<resource>.<action>", for example "inventory.item.view".
Field-level access is just another code, for example "hr.employee.salary.view".
Each module registers its codes once (from its own app) and they are synced to the
database after migrate so administrators can assign them to roles:

    register_permissions('inventory', [
        PermissionDef('inventory.item.view', 'View items', 'Items'),
        PermissionDef('inventory.item.delete', 'Delete items', 'Items'),
    ])
"""
from dataclasses import dataclass

from .constants import WILDCARD

_PERMISSIONS = {}


@dataclass(frozen=True)
class PermissionDef:
    code: str
    label: str
    group: str
    scopable: bool = True  # False for permissions that are never limited to own/team/branch records


def register_permissions(module_key, definitions):
    for definition in definitions:
        if definition.code != WILDCARD and not definition.code.startswith(f'{module_key}.'):
            raise ValueError(f'Permission "{definition.code}" must start with "{module_key}.".')
        _PERMISSIONS[definition.code] = (module_key, definition)


def get_registered_permissions():
    return [(module_key, definition) for module_key, definition in _PERMISSIONS.values()]
