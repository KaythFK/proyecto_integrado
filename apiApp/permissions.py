from rest_framework.permissions import SAFE_METHODS, BasePermission

from config.utils import delegacion_del_delegado

ROLES = ('Administrador', 'Coordinador', 'Delegado', 'Profesional')


def roles_de(usuario):
    """Roles del SGR que tiene el usuario; el superusuario cuenta como Administrador."""
    if not usuario or not usuario.is_authenticated:
        return set()
    roles = set(usuario.groups.filter(name__in=ROLES).values_list('name', flat=True))
    if usuario.is_superuser:
        roles.add('Administrador')
    return roles


def rol_principal(usuario):
    roles = roles_de(usuario)
    return next((rol for rol in ROLES if rol in roles), None)


def es_administrador(usuario):
    return 'Administrador' in roles_de(usuario)


def delegacion_de(usuario):
    """Delegación a la que se limita un Delegado; None para los roles con alcance global."""
    return delegacion_del_delegado(usuario)


class TieneRol(BasePermission):
    message = 'Su usuario no tiene un rol habilitado en el SGR.'

    def has_permission(self, request, view):
        return bool(roles_de(request.user))


class EsAdministrador(BasePermission):
    message = 'Solo el perfil Administrador puede realizar esta acción.'

    def has_permission(self, request, view):
        return es_administrador(request.user)


def permiso_por_roles(lectura=ROLES, escritura=('Administrador',)):
    """Permiso que separa los roles que pueden consultar (GET) de los que pueden registrar, modificar o eliminar."""

    class PermisoPorRoles(BasePermission):
        message = 'No tiene permiso para realizar esta acción.'

        def has_permission(self, request, view):
            permitidos = lectura if request.method in SAFE_METHODS else escritura
            if roles_de(request.user) & set(permitidos):
                return True
            accion = 'consultar' if request.method in SAFE_METHODS else 'modificar'
            self.message = f'Su perfil no puede {accion} este recurso. Perfiles permitidos: {", ".join(permitidos)}.'
            return False

    return PermisoPorRoles
