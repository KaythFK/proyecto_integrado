from drf_spectacular.utils import OpenApiExample, OpenApiResponse, extend_schema, extend_schema_view, inline_serializer
from rest_framework import serializers
from rest_framework.decorators import api_view
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from rest_framework_simplejwt.views import TokenBlacklistView, TokenObtainPairView, TokenRefreshView

from actividadApp.views import periodo_vigente
from administracionApp.models import Periodo
from usuariosApp.models import ClaveTemporal

from .permissions import delegacion_de, rol_principal

ERROR = inline_serializer('Error', {
    'error': serializers.BooleanField(),
    'codigo': serializers.IntegerField(),
    'mensaje': serializers.CharField(),
})

TOKENS = inline_serializer('TokensRenovados', {
    'access': serializers.CharField(),
    'refresh': serializers.CharField(),
})
TOKENS_CON_ROL = inline_serializer('TokensConRol', {
    'refresh': serializers.CharField(),
    'access': serializers.CharField(),
    'rol': serializers.CharField(),
})


class ObtenerTokenSerializer(TokenObtainPairSerializer):
    default_error_messages = {
        'no_active_account': 'Usuario o contraseña incorrectos, o la cuenta está desactivada.',
    }

    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)
        token['rol'] = rol_principal(user)
        return token

    def validate(self, attrs):
        datos = super().validate(attrs)
        if ClaveTemporal.objects.filter(usuario=self.user).exists():
            raise PermissionDenied('Debe cambiar su contraseña temporal en el sistema web antes de usar la API.')
        rol = rol_principal(self.user)
        if rol is None:
            raise PermissionDenied('Su usuario no tiene un rol habilitado en el SGR.')
        datos['rol'] = rol
        return datos


@extend_schema_view(post=extend_schema(
    tags=['Autenticación'],
    summary='Obtener access y refresh token',
    description=(
        'Recibe el usuario y la contraseña del SGR y entrega un access token (15 minutos) y un refresh token. '
        'Se permiten 5 intentos por minuto. Los usuarios con contraseña temporal deben cambiarla antes en el sistema web.'
    ),
    examples=[
        OpenApiExample('Credenciales', value={'username': 'usuario@laserena.cl', 'password': 'Clave#2026'}, request_only=True),
        OpenApiExample('Tokens entregados', value={'refresh': 'eyJhbGciOi...', 'access': 'eyJhbGciOi...', 'rol': 'Administrador'},
                       response_only=True, status_codes=['200']),
    ],
    responses={
        200: OpenApiResponse(TOKENS_CON_ROL, description='Credenciales válidas: entrega los tokens y el rol del usuario.'),
        400: OpenApiResponse(ERROR, description='Falta el usuario o la contraseña.'),
        401: OpenApiResponse(ERROR, description='Usuario o contraseña incorrectos.'),
        403: OpenApiResponse(ERROR, description='Contraseña temporal pendiente o usuario sin rol.'),
        429: OpenApiResponse(ERROR, description='Demasiados intentos en un minuto.'),
    },
))
class ObtenerTokenView(TokenObtainPairView):
    serializer_class = ObtenerTokenSerializer
    throttle_scope = 'token'


@extend_schema_view(post=extend_schema(
    tags=['Autenticación'],
    summary='Renovar el access token',
    description='Recibe un refresh token vigente y entrega un nuevo access token y un nuevo refresh token. El refresh token usado queda inválido.',
    examples=[
        OpenApiExample('Refresh token', value={'refresh': 'eyJhbGciOi...'}, request_only=True),
        OpenApiExample('Tokens renovados', value={'access': 'eyJhbGciOi...', 'refresh': 'eyJhbGciOi...'},
                       response_only=True, status_codes=['200']),
    ],
    responses={
        200: OpenApiResponse(TOKENS, description='Nuevo par de tokens.'),
        400: OpenApiResponse(ERROR, description='Falta el refresh token.'),
        401: OpenApiResponse(ERROR, description='Refresh token vencido, inválido o ya utilizado.'),
    },
))
class RenovarTokenView(TokenRefreshView):
    pass


@extend_schema_view(post=extend_schema(
    tags=['Autenticación'],
    summary='Cerrar la sesión',
    description='Anula el refresh token enviado, para que no se pueda volver a usar. El access token vigente vence solo, en un máximo de 15 minutos.',
    examples=[OpenApiExample('Refresh token', value={'refresh': 'eyJhbGciOi...'}, request_only=True)],
    responses={
        200: OpenApiResponse(description='Sesión cerrada.'),
        400: OpenApiResponse(ERROR, description='Falta el refresh token.'),
        401: OpenApiResponse(ERROR, description='Refresh token vencido, inválido o ya anulado.'),
    },
))
class CerrarSesionView(TokenBlacklistView):
    pass


@extend_schema(
    tags=['Autenticación'],
    summary='Perfil del usuario del token',
    description='Indica a qué usuario, rol y delegación corresponde el access token enviado, el período vigente (null si no hay uno abierto) y la lista de períodos, del más reciente al más antiguo.',
    responses={
        200: inline_serializer('Perfil', {
            'usuario': serializers.CharField(),
            'nombre': serializers.CharField(),
            'rol': serializers.CharField(),
            'delegacion': serializers.CharField(allow_null=True),
            'periodo': inline_serializer('PeriodoVigente', {
                'id_periodo': serializers.IntegerField(),
                'nombre': serializers.CharField(),
                'fecha_inicio': serializers.DateField(),
                'fecha_termino': serializers.DateField(),
                'estado': serializers.CharField(),
            }, allow_null=True),
            'periodos': inline_serializer('PeriodoLista', {
                'id_periodo': serializers.IntegerField(),
                'nombre': serializers.CharField(),
                'fecha_inicio': serializers.DateField(),
                'fecha_termino': serializers.DateField(),
                'estado': serializers.CharField(help_text='Abierto, Vencido o Cerrado.'),
            }, many=True),
        }),
        401: OpenApiResponse(ERROR, description='Sin token o con un token vencido.'),
    },
)
@api_view(['GET'])
def mi_perfil(request):
    usuario = request.user
    delegacion = delegacion_de(usuario)
    profesional = getattr(usuario, 'profesional', None)
    if delegacion is None and profesional:
        delegacion = profesional.id_delegacion
    return Response({
        'usuario': usuario.get_username(),
        'nombre': str(profesional) if profesional else (usuario.get_full_name() or usuario.get_username()),
        'rol': rol_principal(usuario),
        'delegacion': str(delegacion) if delegacion else None,
        'periodo': datos_periodo(periodo_vigente()),
        'periodos': [datos_periodo(p) for p in Periodo.objects.order_by('-fecha_inicio')],
    })


def datos_periodo(periodo):
    if periodo is None:
        return None
    return {
        'id_periodo': periodo.id_periodo,
        'nombre': periodo.nombre,
        'fecha_inicio': periodo.fecha_inicio,
        'fecha_termino': periodo.fecha_termino,
        'estado': 'Abierto' if periodo.esta_abierto else 'Vencido' if periodo.cerrado_por_fecha else 'Cerrado',
    }
