"""identity domain module.

Owns user identity and authentication boundaries. Other modules consume
AuthenticatedPrincipal / user_id only — never password or session secrets.
"""

from atlas.modules.identity.domain import AuthenticatedPrincipal

__all__ = ["AuthenticatedPrincipal"]
